# Native C ABI fixture verification

The native bridge contract is tested against a small, repository-controlled C shared
library on Linux. The fixture exports only three fixed functions: a signed 32-bit
addition, a 64-bit floating-point multiplication, and a boolean predicate.

The Python test adapter loads the compiled fixture from a temporary test directory and
binds those known symbols to fixed Thangix function IDs. Thangix code can call only the
IDs registered in the test's `NativeBridge`; it cannot provide a library path, symbol
name, ABI signature, or capability.

The fixture is compiled with the system C compiler during the unit test. The test is
skipped on platforms that are not Linux or do not provide `cc`. The existing Windows
CI job continues to run the full platform-independent NativeBridge tests.

This is an integration smoke test for the scalar ABI boundary, not a production dynamic
loader. Production embedding applications remain responsible for securely selecting,
loading, and registering native functions. No `ctypes`, `cffi`, `dlopen`, JNI, or
arbitrary symbol resolution is exposed to Thangix programs.
