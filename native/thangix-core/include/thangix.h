#ifndef THANGIX_H
#define THANGIX_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define THANGIX_ABI_VERSION 1u
#define THANGIX_EXEC_OK 0
#define THANGIX_EXEC_NULL_POINTER 1
#define THANGIX_EXEC_INVALID_LENGTH 2
#define THANGIX_EXEC_INVALID_BUDGET 3
#define THANGIX_EXEC_INVALID_BYTECODE 10
#define THANGIX_EXEC_STEP_LIMIT 11
#define THANGIX_EXEC_VM_ERROR 12
#define THANGIX_EXEC_ARITHMETIC_OVERFLOW 13

typedef struct ThangixExecutionResult {
    uint32_t value_kind;       /* 0 = no value, 1 = i64, 2 = bool */
    int64_t value_i64;         /* integer value, or 0/1 for bool */
    uint64_t steps;
    uint64_t max_stack_depth;
} ThangixExecutionResult;

uint32_t thangix_abi_version(void);
uint64_t thangix_execution_max_steps_v1(void);
uint64_t thangix_execution_default_steps_v1(void);

/*
 * Executes a borrowed THXB v1 buffer. The caller owns both buffers.
 * result must be writable and must not overlap bytecode.
 * bytecode must remain readable for bytecode_length bytes during the call.
 * max_steps must be in [1, thangix_execution_max_steps_v1()].
 * No pointers are retained. The VM has no filesystem, network, or process access.
 * The result is initialized on all return paths with a non-null output pointer.
 */
int32_t thangix_execute_bytecode_v1(
    const uint8_t *bytecode,
    size_t bytecode_length,
    uint64_t max_steps,
    ThangixExecutionResult *result
);

#ifdef __cplusplus
}
#endif

#endif
