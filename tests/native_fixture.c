#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

int32_t thangix_fixture_add_i32(int32_t left, int32_t right) {
    return left + right;
}

double thangix_fixture_scale_f64(double value, double factor) {
    return value * factor;
}

bool thangix_fixture_is_positive(int32_t value) {
    return value > 0;
}

size_t thangix_fixture_reverse_bytes(
    const uint8_t *input,
    size_t input_length,
    uint8_t *output,
    size_t output_capacity
) {
    if (input_length > output_capacity) {
        return SIZE_MAX;
    }
    for (size_t index = 0; index < input_length; ++index) {
        output[index] = input[input_length - index - 1];
    }
    return input_length;
}
