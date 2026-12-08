#include <stdbool.h>
#include <stdint.h>

int32_t thangix_fixture_add_i32(int32_t left, int32_t right) {
    return left + right;
}

double thangix_fixture_scale_f64(double value, double factor) {
    return value * factor;
}

bool thangix_fixture_is_positive(int32_t value) {
    return value > 0;
}
