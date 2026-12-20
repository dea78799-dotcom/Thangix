# Contributing to Thangix

Thangix is an experimental programming-language project. Contributions should preserve language compatibility, security boundaries, and reproducible tests.

## Before opening a pull request

1. Check existing issues and pull requests for related work.
2. Keep each change focused and explain its motivation.
3. Add or update tests for behavior changes and bug fixes.
4. Update documentation when user-visible behavior or language semantics change.
5. Run the test suite:

   ```bash
   python -m unittest discover -s tests -v
   ```

6. Run relevant examples and include the exact commands and results in the pull request.

Do not claim a test passed unless it was actually run. Identify the Python version and operating system when reporting local results.

## Language and runtime changes

- Preserve existing behavior unless a change is explicitly intended and documented.
- Treat parser, semantic analysis, runtime, standard-library, and CLI behavior as separate compatibility surfaces.
- Add regression tests for reported defects.
- Do not weaken import restrictions, file-system sandboxing, resource limits, or diagnostics without a documented security and compatibility review.
- Avoid adding dependencies unless they are necessary and their maintenance, license, and security implications have been reviewed.

## Submitting code

Submit changes through a pull request with:
- A concise problem statement.
- A summary of the implementation.
- Tests added or changed.
- Commands actually run and their results.
- Compatibility, security, and performance considerations where relevant.

Only submit work that you created yourself or are authorized to contribute. Identify copied or adapted code and its source and license. Do not submit secrets, credentials, private data, or code whose licensing is unclear.

Submitting a contribution does not, by itself, transfer ownership of your work or grant the project rights beyond permissions that apply under the project's eventual license and applicable platform terms. No separate contributor license agreement is currently specified.
