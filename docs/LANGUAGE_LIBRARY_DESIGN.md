# Language Standard Library — Architecture and API Design

**Status:** Design baseline; implementation in progress in PR #15  
**Library name:** `Language`  
**Thangix import name:** `language`  
**Target:** Thangix Standard Library v1

This document defines the first implementation contract for the Language library. It is deliberately aligned with the current Thangix interpreter: imports are trusted built-in module names, calls use positional arguments, standard modules expose direct members, and execution is synchronous. This design does not enable user-defined imports or arbitrary host-language imports.

## 1. Goals

Language provides four related capabilities:

1. Identify the likely language of text.
2. Translate text through an explicitly configured translation provider.
3. Report country/region context when a trustworthy source is available.
4. Apply locale, time-zone, and Unicode text-normalization rules.

The library must distinguish language from country. Text such as Vietnamese does not prove that its author lives in Vietnam. Country results must include their source and confidence, and may be unknown.

## 2. Non-goals and constraints

- No silent GPS access, IP lookup, telemetry, or background transmission.
- No claim that country can be inferred reliably from text alone.
- No network access from the Language core.
- No provider credentials embedded in `.thx` source code.
- No arbitrary Python imports or user-supplied provider modules.
- No asynchronous API in v1; calls are synchronous and must use strict timeouts.
- No promise of offline machine translation unless a local translation model is separately packaged and validated.
- No change to the existing import security allowlist until implementation is reviewed.

## 3. Architecture

The public surface is one built-in module, imported as:

```thangix
import language
```

The implementation is separated into these layers:

| Layer | Responsibility | Network |
|---|---|---|
| Public API | Validate arguments and return stable Thangix values | No |
| Core | Unicode normalization, language catalog, locale parsing, result validation | No |
| Detection engine | Rank likely languages using a bundled, bounded offline method | No |
| Context resolver | Read only explicitly supplied host context or permitted locale settings | No |
| Provider adapters | Translation and optional coarse country lookup | Yes, only when configured |
| Runtime bridge | Convert internal errors into standard Thangix diagnostics | No direct network |

Provider adapters are registered by the Python host/runtime configuration, not dynamically imported by a Thangix program. This preserves the current trusted-module model.

### 3.1 Provider contracts

A provider adapter must declare its provider ID, supported operations, supported language codes, timeout policy, and whether it sends user text or location-derived data externally.

Translation providers must:
- accept plain text and source/target language codes;
- return translated text plus provider and language metadata;
- reject unsupported languages by raising `UnsupportedLanguageError` from `thangix.stdlib`; the runtime maps this to `E3013`, while timeout/unavailability remains `E3011`;
- enforce request and response size limits;
- use a finite timeout and bounded retries (default: no automatic retry);
- never log source text, translated text, credentials, or location by default.

Country providers, if enabled by the host, may return only a coarse country/region estimate. IP-based lookup must be an explicit host opt-in, must not run by default, and must not be described as a precise residential location. GPS is out of scope for v1.

## 4. Public API v1

All calls below use positional arguments because the current Thangix parser does not define named-argument calls. Results are Thangix dictionaries and arrays containing only supported primitive/collection values.

### 4.1 Language detection

```thangix
import language

let result = language.detect("Xin chào thế giới")
print(result["language"])
print(result["code"])
print(result["confidence"])
```

Contract:

- `language.detect(text)`
- Input: one UTF-8 string, bounded by the standard-library string limit.
- Output dictionary:
  - `language`: display name, or `"Unknown"`;
  - `code`: BCP 47-compatible language tag where known, or `null`;
  - `confidence`: number from 0.0 to 1.0; a locale-derived region is returned with `0.0` confidence because it does not establish the user's actual location;
  - `alternatives`: bounded array of candidate dictionaries with `code` and `confidence`.
- Detection is best-effort. Very short, mixed-language, numeric-only, or ambiguous text may return `Unknown` or low confidence. Script-only guesses require at least two distinctive letters and at least 80% of all letters to belong to the recognized script.
- The detector is offline and must not send text to a provider.

### 4.2 Translation

```thangix
import language

let result = language.translate("Hello world", "vi")
print(result["text"])
print(result["source_code"])
print(result["target_code"])
print(result["provider"])
```

Contract:

- `language.translate(text, target_code)`
- The source language is detected automatically. A later API revision may add an explicit-source overload only if it can be introduced without ambiguity.
- Output dictionary:
  - `text`: translated text;
  - `source_code`: detected source language tag, or `null` if unavailable;
  - `target_code`: normalized target language tag;
  - `provider`: provider identifier.
- Requires a translation provider explicitly configured by the host. If none is configured, return a stable provider-unavailable diagnostic; do not silently contact a service.
- Translation is synchronous in v1. The host-injected provider must enforce a finite timeout and bounded input/output sizes; the interpreter cannot safely interrupt an arbitrary synchronous host callback.
- Preserve line breaks and basic text structure where the provider supports it. Do not promise perfect preservation of arbitrary markup or source code.

### 4.3 Country and region context

```thangix
import language

let country = language.country()
print(country["name"])
print(country["code"])
print(country["source"])
print(country["confidence"])
```

Contract:

- `language.country()`
- Output dictionary:
  - `name`: country display name, or `null`;
  - `code`: ISO 3166-1 alpha-2 code, or `null`;
  - `region`: optional region/subdivision, or `null`;
  - `source`: one of `"host_config"`, `"locale"`, `"provider"`, or `"unknown"`;
  - `confidence`: number from 0.0 to 1.0. For locale-derived country results, this is `0.0` because locale is configuration context, not evidence of geographic location.
- Resolution order: explicit host-provided country context, then a valid region in the configured locale, then an explicitly enabled provider. Otherwise return unknown.
- Language detection must never be used as evidence of country.
- The core must not request GPS or perform IP lookup. Provider-based country estimation is disabled unless the host explicitly enables it.

### 4.4 Locale

```thangix
import language

let current = language.locale()
print(current["tag"])
print(current["language_code"])
print(current["region_code"])
print(current["source"])
```

Contract:

- `language.locale()`
- Output dictionary:
  - `tag`: normalized locale tag, such as `"vi-VN"`, or `null`;
  - `language_code`: language subtag, or `null`;
  - `region_code`: region subtag, or `null`;
  - `source`: `"host_config"`, `"system_locale"`, or `"unknown"`.
- Locale is configuration, not proof of nationality or residence.
- Locale parsing and canonicalization are offline.

### 4.5 Time zone

```thangix
import language

let zone = language.timezone()
print(zone["name"])
print(zone["source"])
```

Contract:

- `language.timezone()`
- Output dictionary:
  - `name`: IANA time-zone identifier when available, otherwise `null`;
  - `utc_offset_minutes`: current offset in minutes, or `null`;
  - `is_dst`: daylight-saving indicator, or `null`;
  - `source`: `"host_config"`, `"system"`, or `"unknown"`.
- Use the host time-zone database; do not infer a time zone from language.
- Offsets are time-dependent and must be calculated for the current instant.

### 4.6 Unicode normalization

```thangix
import language

let normalized = language.normalize("cafe", "NFC")
print(normalized)
```

Contract:

- `language.normalize(text)` defaults to NFC.
- `language.normalize(text, form)` accepts only `"NFC"`, `"NFD"`, `"NFKC"`, or `"NFKD"`.
- Output: normalized string.
- This operation is deterministic and offline. It must not trim, translate, case-fold, or otherwise rewrite text beyond the selected Unicode normalization form.

### 4.7 Language catalog

```thangix
import language

let items = language.languages()
for item in items {
    print(item["name"])
    print(item["code"])
}
```

Contract:

- `language.languages()`
- Output: bounded array of dictionaries with `code`, `name`, and `native_name`.
- Codes use BCP 47 language tags where applicable.
- The catalog is bundled, deterministic, and independent of network availability.
- The initial catalog scope must be documented and tested; do not claim universal coverage.

## 5. Error contract

Language-specific errors use the existing standard-library diagnostic family where possible. Proposed new stable codes:

| Code | Meaning |
|---|---|
| E3010 | Translation provider is not configured |
| E3011 | Translation provider timed out or is unavailable |
| E3012 | Provider returned an invalid or oversized response |
| E3013 | Requested language is unsupported |
| E3014 | Invalid locale, time-zone, or normalization option |

Existing codes E3001-E3009 remain unchanged. Errors must include actionable hints and the source location of the calling statement through the existing runtime bridge. Provider secrets and response payloads must not appear in diagnostics.

## 6. Resource and privacy limits

Initial limits (subject to alignment with existing standard-library constants):

- Input text: at most 1,000,000 characters.
- Translation response: at most 1,000,000 characters.
- Detection alternatives: at most 5.
- Catalog result: bounded and deterministic.
- Provider timeout: the host provider must enforce a finite timeout; the interpreter validates output size but cannot pre-empt arbitrary host code.
- Retries: zero by default.
- No persistent text, location, or translation-history storage.
- No network calls from detection, normalization, locale, time-zone, or catalog operations.

## 7. Implementation sequence and completion gate

1. Define immutable internal result/error contracts and language-tag validation.
2. Implement the offline catalog and Unicode normalization.
3. Implement deterministic locale and time-zone resolution from host configuration/system settings.
4. Implement offline language detection with confidence calibration and ambiguity tests.
5. Add the translation-provider interface and one reviewed adapter.
6. Add optional coarse country-provider integration behind explicit host configuration.
7. Register the trusted `language` module in the existing standard-library allowlist.
8. Add unit, integration, error-contract, privacy, size-limit, timeout, and provider-failure tests.
9. Update standard-library documentation and examples only after the API is implemented.
10. Verify on CI; use Termux only for behavior that depends on Android/Termux.

The v1 implementation is complete only when all seven public API operations have tests, translation works through a configured provider, country results report provenance correctly, offline operations make no network requests, and all existing standard-library tests remain green.

## 8. Compatibility decisions

- Keep the public import as `import language`.
- Keep API calls flat (`language.detect()`, `language.country()`, etc.) to match the current standard-module object model; do not require nested namespaces.
- Use positional arguments only.
- Keep the provider implementation in trusted Python runtime code, not in user-importable `.thx` modules.
- Do not change existing modules or runtime semantics as part of the initial Language implementation.

## 9. Current implementation boundary

The first implementation slice provides offline detection, catalog lookup, Unicode normalization, system-locale and system-time-zone reporting, and a host-injected translation callback. The current `country()` implementation only maps a recognized region in the system locale; it does not perform GPS/IP lookup or invoke a country provider. No concrete translation service adapter is bundled yet. These are deliberate boundaries, not claims that the provider-backed features are already complete.

The translation callback is trusted Python host code. It must enforce its own finite network timeout because the synchronous interpreter cannot safely terminate an arbitrary host callback. The CLI has no configured translation provider by default.
