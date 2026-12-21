use crate::{BackendError, ENTRY_SYMBOL, ObjectArtifact, validate_elf_object};
use sha2::{Digest, Sha256};

const MANIFEST_MAGIC: &[u8; 4] = b"THXM";
const LEGACY_MANIFEST_VERSION: u16 = 1;
const MANIFEST_VERSION: u16 = 2;
const OBJECT_FORMAT_ELF64_LE: u8 = 1;
const OBJECT_FORMAT_NAME: &str = "elf64-little-endian";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AbiVersion {
    major: u16,
    minor: u16,
}

impl AbiVersion {
    pub const fn new(major: u16, minor: u16) -> Self {
        Self { major, minor }
    }

    pub const fn major(self) -> u16 {
        self.major
    }

    pub const fn minor(self) -> u16 {
        self.minor
    }
}

/// Describes one emitted object without loading or executing it.
///
/// CRC32 detects accidental corruption. V2 additionally carries SHA-256 for
/// strong content-integrity checking; neither digest authenticates the producer.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ArtifactManifest {
    manifest_version: u16,
    abi_version: AbiVersion,
    target_triple: String,
    object_format: String,
    entry_symbol: String,
    object_size: u64,
    checksum: u32,
    sha256: Option<[u8; 32]>,
}

impl ArtifactManifest {
    pub fn new(artifact: &ObjectArtifact, abi_version: AbiVersion) -> Self {
        Self {
            manifest_version: MANIFEST_VERSION,
            abi_version,
            target_triple: artifact.target_triple.clone(),
            object_format: OBJECT_FORMAT_NAME.to_owned(),
            entry_symbol: ENTRY_SYMBOL.to_owned(),
            object_size: artifact.bytes.len() as u64,
            checksum: crc32fast::hash(&artifact.bytes),
            sha256: Some(Sha256::digest(&artifact.bytes).into()),
        }
    }

    pub const fn manifest_version(&self) -> u16 {
        self.manifest_version
    }

    pub const fn abi_version(&self) -> AbiVersion {
        self.abi_version
    }

    pub fn target_triple(&self) -> &str {
        &self.target_triple
    }

    pub fn object_format(&self) -> &str {
        &self.object_format
    }

    pub fn entry_symbol(&self) -> &str {
        &self.entry_symbol
    }

    pub const fn object_size(&self) -> u64 {
        self.object_size
    }

    /// Returns the integrity algorithms recorded by this manifest version.
    pub const fn checksum_algorithm(&self) -> &'static str {
        if self.sha256.is_some() {
            "sha256+crc32"
        } else {
            "crc32"
        }
    }

    /// Returns the SHA-256 digest, or `None` for a legacy v1 manifest.
    pub const fn sha256_digest(&self) -> Option<&[u8; 32]> {
        self.sha256.as_ref()
    }

    pub const fn checksum(&self) -> u32 {
        self.checksum
    }

    /// Encode the manifest using the deterministic THXM binary format.
    pub fn to_bytes(&self) -> Result<Vec<u8>, BackendError> {
        self.validate_metadata()?;
        let target = self.target_triple.as_bytes();
        let entry = self.entry_symbol.as_bytes();
        let target_len = u16::try_from(target.len())
            .map_err(|_| invalid_manifest("target triple is too long"))?;
        let entry_len =
            u16::try_from(entry.len()).map_err(|_| invalid_manifest("entry symbol is too long"))?;

        let mut bytes = Vec::with_capacity(27 + target.len() + entry.len() + 32);
        bytes.extend_from_slice(MANIFEST_MAGIC);
        bytes.extend_from_slice(&self.manifest_version.to_le_bytes());
        bytes.extend_from_slice(&self.abi_version.major.to_le_bytes());
        bytes.extend_from_slice(&self.abi_version.minor.to_le_bytes());
        bytes.extend_from_slice(&target_len.to_le_bytes());
        bytes.extend_from_slice(target);
        bytes.push(OBJECT_FORMAT_ELF64_LE);
        bytes.extend_from_slice(&entry_len.to_le_bytes());
        bytes.extend_from_slice(entry);
        bytes.extend_from_slice(&self.object_size.to_le_bytes());
        bytes.extend_from_slice(&self.checksum.to_le_bytes());
        if let Some(digest) = self.sha256 {
            bytes.extend_from_slice(&digest);
        }
        Ok(bytes)
    }

    /// Decode a THXM v1 or v2 manifest. Unknown versions and trailing bytes are rejected.
    pub fn from_bytes(bytes: &[u8]) -> Result<Self, BackendError> {
        let mut cursor = Cursor::new(bytes);
        if cursor.take(4)? != MANIFEST_MAGIC {
            return Err(invalid_manifest("invalid manifest magic"));
        }
        let manifest_version = cursor.u16()?;
        if manifest_version != LEGACY_MANIFEST_VERSION && manifest_version != MANIFEST_VERSION {
            return Err(invalid_manifest("unsupported manifest version"));
        }
        let abi_version = AbiVersion::new(cursor.u16()?, cursor.u16()?);
        let target_len = usize::from(cursor.u16()?);
        let target_triple = std::str::from_utf8(cursor.take(target_len)?)
            .map_err(|_| invalid_manifest("target triple is not valid UTF-8"))?
            .to_owned();
        let object_format = match cursor.u8()? {
            OBJECT_FORMAT_ELF64_LE => OBJECT_FORMAT_NAME.to_owned(),
            _ => return Err(invalid_manifest("unsupported object format")),
        };
        let entry_len = usize::from(cursor.u16()?);
        let entry_symbol = std::str::from_utf8(cursor.take(entry_len)?)
            .map_err(|_| invalid_manifest("entry symbol is not valid UTF-8"))?
            .to_owned();
        let object_size = cursor.u64()?;
        let checksum = cursor.u32()?;
        let sha256 = if manifest_version == MANIFEST_VERSION {
            Some(cursor.take(32)?.try_into().expect("32-byte digest"))
        } else {
            None
        };
        if !cursor.is_empty() {
            return Err(invalid_manifest("manifest contains trailing bytes"));
        }

        let manifest = Self {
            manifest_version,
            abi_version,
            target_triple,
            object_format,
            entry_symbol,
            object_size,
            checksum,
            sha256,
        };
        manifest.validate_metadata()?;
        Ok(manifest)
    }

    pub fn validate_artifact(
        &self,
        artifact: &ObjectArtifact,
        supported_abi: AbiVersion,
    ) -> Result<(), BackendError> {
        self.validate_bytes(&artifact.target_triple, &artifact.bytes, supported_abi)
    }

    /// Validate untrusted object bytes before any future linker or loader sees them.
    pub fn validate_bytes(
        &self,
        target_triple: &str,
        object_bytes: &[u8],
        supported_abi: AbiVersion,
    ) -> Result<(), BackendError> {
        self.validate_metadata()?;
        if self.abi_version.major != supported_abi.major
            || self.abi_version.minor > supported_abi.minor
        {
            return Err(invalid_manifest("artifact ABI version is not supported"));
        }
        if self.target_triple != target_triple {
            return Err(invalid_manifest(
                "artifact target triple does not match manifest",
            ));
        }
        if self.object_size != object_bytes.len() as u64 {
            return Err(invalid_manifest("artifact size does not match manifest"));
        }
        if self.checksum != crc32fast::hash(object_bytes) {
            return Err(invalid_manifest("artifact CRC32 checksum mismatch"));
        }
        if let Some(expected_digest) = self.sha256 {
            let actual_digest: [u8; 32] = Sha256::digest(object_bytes).into();
            if expected_digest != actual_digest {
                return Err(invalid_manifest("artifact SHA-256 digest mismatch"));
            }
        }
        let expected_machine = match target_triple {
            "x86_64-unknown-linux-gnu" => 62,
            "aarch64-unknown-linux-gnu" => 183,
            _ => return Err(invalid_manifest("unsupported artifact target")),
        };
        validate_elf_object(object_bytes, expected_machine)
            .map_err(|error| invalid_manifest(&format!("invalid object: {error}")))?;
        Ok(())
    }

    fn validate_metadata(&self) -> Result<(), BackendError> {
        if self.manifest_version != LEGACY_MANIFEST_VERSION
            && self.manifest_version != MANIFEST_VERSION
        {
            return Err(invalid_manifest("unsupported manifest version"));
        }
        if (self.manifest_version == MANIFEST_VERSION) != self.sha256.is_some() {
            return Err(invalid_manifest(
                "manifest version and SHA-256 field do not match",
            ));
        }
        if self.target_triple.is_empty() || self.target_triple.len() > usize::from(u16::MAX) {
            return Err(invalid_manifest("invalid target triple length"));
        }
        if self.object_format != OBJECT_FORMAT_NAME {
            return Err(invalid_manifest("unsupported object format"));
        }
        if self.entry_symbol != ENTRY_SYMBOL {
            return Err(invalid_manifest("unexpected native entry symbol"));
        }
        if self.object_size == 0 {
            return Err(invalid_manifest("empty object artifacts are invalid"));
        }
        Ok(())
    }
}

fn invalid_manifest(message: &str) -> BackendError {
    BackendError::InvalidManifest(message.to_owned())
}

struct Cursor<'a> {
    bytes: &'a [u8],
    offset: usize,
}

impl<'a> Cursor<'a> {
    const fn new(bytes: &'a [u8]) -> Self {
        Self { bytes, offset: 0 }
    }

    fn take(&mut self, length: usize) -> Result<&'a [u8], BackendError> {
        let end = self
            .offset
            .checked_add(length)
            .ok_or_else(|| invalid_manifest("manifest length overflow"))?;
        let value = self
            .bytes
            .get(self.offset..end)
            .ok_or_else(|| invalid_manifest("truncated manifest"))?;
        self.offset = end;
        Ok(value)
    }

    fn u8(&mut self) -> Result<u8, BackendError> {
        Ok(self.take(1)?[0])
    }

    fn u16(&mut self) -> Result<u16, BackendError> {
        Ok(u16::from_le_bytes(
            self.take(2)?.try_into().expect("two-byte slice"),
        ))
    }

    fn u32(&mut self) -> Result<u32, BackendError> {
        Ok(u32::from_le_bytes(
            self.take(4)?.try_into().expect("four-byte slice"),
        ))
    }

    fn u64(&mut self) -> Result<u64, BackendError> {
        Ok(u64::from_le_bytes(
            self.take(8)?.try_into().expect("eight-byte slice"),
        ))
    }

    fn is_empty(&self) -> bool {
        self.offset == self.bytes.len()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn manifest_round_trip_is_deterministic() {
        let manifest = ArtifactManifest {
            manifest_version: LEGACY_MANIFEST_VERSION,
            abi_version: AbiVersion::new(1, 0),
            target_triple: "x86_64-unknown-linux-gnu".to_owned(),
            object_format: OBJECT_FORMAT_NAME.to_owned(),
            entry_symbol: ENTRY_SYMBOL.to_owned(),
            object_size: 128,
            checksum: 0x1234_5678,
            sha256: None,
        };
        let encoded = manifest.to_bytes().expect("encode manifest");
        assert_eq!(ArtifactManifest::from_bytes(&encoded), Ok(manifest));
    }

    #[test]
    fn decoder_rejects_truncated_and_trailing_data() {
        let manifest = ArtifactManifest {
            manifest_version: LEGACY_MANIFEST_VERSION,
            abi_version: AbiVersion::new(1, 0),
            target_triple: "x86_64-unknown-linux-gnu".to_owned(),
            object_format: OBJECT_FORMAT_NAME.to_owned(),
            entry_symbol: ENTRY_SYMBOL.to_owned(),
            object_size: 128,
            checksum: 0,
            sha256: None,
        };
        let encoded = manifest.to_bytes().expect("encode manifest");
        assert!(ArtifactManifest::from_bytes(&encoded[..encoded.len() - 1]).is_err());
        let mut trailing = encoded;
        trailing.push(0);
        assert!(ArtifactManifest::from_bytes(&trailing).is_err());
    }
}
