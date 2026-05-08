package com.elderlycare.exception;

import jakarta.validation.ConstraintViolationException;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/**
 * 全局异常处理器。
 *
 * <p>目标是尽快为前端和调试过程提供稳定的错误结构：
 * - timestamp: 出错时间
 * - status: HTTP 状态码
 * - error: 错误类型
 * - message: 人类可读信息
 *
 * <p>这样页面和后续智能体编排层都能更容易消费错误响应。
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

    /**
     * 处理业务层显式抛出的资源不存在异常。
     *
     * @param ex 资源不存在异常
     * @return 标准化 404 响应
     */
    @ExceptionHandler(ResourceNotFoundException.class)
    public ResponseEntity<Map<String, Object>> handleNotFound(ResourceNotFoundException ex) {
        return buildResponse(HttpStatus.NOT_FOUND, ex.getMessage());
    }

    /**
     * 处理请求体字段校验失败。
     *
     * @param ex 方法参数校验异常
     * @return 标准化 400 响应，message 中拼接所有字段错误
     */
    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<Map<String, Object>> handleValidation(MethodArgumentNotValidException ex) {
        String message = ex.getBindingResult()
                .getFieldErrors()
                .stream()
                .map(FieldError::getDefaultMessage)
                .collect(Collectors.joining("; "));
        return buildResponse(HttpStatus.BAD_REQUEST, message);
    }

    /**
     * 处理路径参数、请求参数等场景的约束校验失败。
     *
     * @param ex 约束校验异常
     * @return 标准化 400 响应
     */
    @ExceptionHandler(ConstraintViolationException.class)
    public ResponseEntity<Map<String, Object>> handleConstraintViolation(ConstraintViolationException ex) {
        return buildResponse(HttpStatus.BAD_REQUEST, ex.getMessage());
    }

    /**
     * 处理显式抛出的非法参数异常。
     *
     * @param ex 非法参数异常
     * @return 标准化 400 响应
     */
    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Map<String, Object>> handleIllegalArgument(IllegalArgumentException ex) {
        return buildResponse(HttpStatus.BAD_REQUEST, ex.getMessage());
    }

    /**
     * 处理未被更具体异常处理器捕获的其它异常。
     *
     * @param ex 未知异常
     * @return 标准化 500 响应
     */
    @ExceptionHandler(Exception.class)
    public ResponseEntity<Map<String, Object>> handleOther(Exception ex) {
        return buildResponse(HttpStatus.INTERNAL_SERVER_ERROR, ex.getMessage());
    }

    /**
     * 构造统一格式的错误响应体。
     *
     * @param status HTTP 状态码
     * @param message 人类可读错误消息
     * @return 包含时间、状态、错误名和消息的响应对象
     */
    private ResponseEntity<Map<String, Object>> buildResponse(HttpStatus status, String message) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("timestamp", OffsetDateTime.now());
        body.put("status", status.value());
        body.put("error", status.getReasonPhrase());
        body.put("message", message);
        return ResponseEntity.status(status).body(body);
    }
}
