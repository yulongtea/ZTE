package com.elderlycare.agent.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;

/**
 * 工具参数解析与校验器。
 *
 * <p>编排层接收到的 `tool.args` 仍是通用 JSON，因此需要在进入具体执行器前，
 * 转成对应工具的强类型参数 DTO，并走 Bean Validation 约束校验。
 *
 * <p>这样可以避免把 `Map<String, Object>` 深度透传到 service 和 repository，
 * 降低维护成本。
 */
@Component
public class ToolArgumentResolver {
    /**
     * JSON 对象映射器。
     */
    private final ObjectMapper objectMapper;
    /**
     * Bean Validation 校验器。
     */
    private final Validator validator;

    /**
     * @param objectMapper Jackson 对象映射器
     * @param validator Bean Validation 校验器
     */
    public ToolArgumentResolver(ObjectMapper objectMapper, Validator validator) {
        this.objectMapper = objectMapper;
        this.validator = validator;
    }

    /**
     * 将通用 JSON 参数转为强类型 DTO，并执行约束校验。
     *
     * @param args 原始 JSON 参数
     * @param targetType 目标 DTO 类型
     * @param <T> DTO 泛型
     * @return 转换后的参数对象
     */
    public <T> T resolve(JsonNode args, Class<T> targetType) {
        T value = objectMapper.convertValue(args, targetType);
        Set<ConstraintViolation<T>> violations = validator.validate(value);
        if (!violations.isEmpty()) {
            throw new IllegalArgumentException(violations.stream()
                    .map(ConstraintViolation::getMessage)
                    .collect(Collectors.joining("; ")));
        }
        return value;
    }
}
