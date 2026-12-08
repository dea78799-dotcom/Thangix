#include <stddef.h>
#include <stdint.h>
#include <string.h>

/* Test-only fixed THXR v1 schema validator. No dynamic symbols or runtime loader. */
size_t thangix_thxr_validate_echo(
    const uint8_t *input,
    size_t input_length,
    uint8_t *output,
    size_t output_capacity
) {
    static const uint8_t expected[] = {
        0x54, 0x48, 0x58, 0x52, /* THXR */
        0x01, 0x00, 0x00, 0x00, /* format 1.0 */
        0x34, 0x12, 0x00, 0x00, /* schema ID 0x1234 */
        0x02, 0x00,             /* schema version 2 */
        0x03, 0x00,             /* three fields */
        0x0e, 0x00, 0x00, 0x00, /* payload length 14 */
        0xd6, 0xff, 0xff, 0xff, /* i32 -42 */
        0x01,                   /* bool true */
        0x05, 0x00, 0x00, 0x00, /* UTF-8 byte length 5 */
        0x68, 0x65, 0x6c, 0x6c, 0x6f /* hello */
    };
    const size_t expected_length = sizeof(expected);
    if (input == NULL || output == NULL ||
        input_length != expected_length || output_capacity < expected_length) {
        return 0;
    }
    if (memcmp(input, expected, expected_length) != 0) {
        return 0;
    }
    memcpy(output, input, expected_length);
    return expected_length;
}
