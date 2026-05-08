package com.elderlycare.controller;

import com.elderlycare.dto.CreateMessageRequest;
import com.elderlycare.model.ConversationMessage;
import com.elderlycare.service.ConversationService;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.DeleteMapping;

/**
 * 会话控制器。
 *
 * <p>把消息读写拆到独立控制器，可以避免把 {@code UserController} 做成“万能控制器”，
 * 也更符合资源设计：session 是一级业务对象，message 是其子资源。
 *
 * <p>当前控制器只承担 HTTP 协议层职责：
 * - 解析路径参数和请求体
 * - 触发 Bean Validation 校验
 * - 将业务动作委托给 {@link ConversationService}
 *
 * <p>它不负责任何消息路由、模型调用或状态编排逻辑，这些能力后续应继续下沉到 service 层。
 */
@RestController
@RequestMapping(path = "/api/sessions", produces = MediaType.APPLICATION_JSON_VALUE)
public class ConversationController {
    /**
     * 对话域业务入口，负责会话摘要与消息的查询、创建。
     */
    private final ConversationService conversationService;

    /**
     * @param conversationService 会话服务，封装会话与消息相关业务能力
     */
    public ConversationController(ConversationService conversationService) {
        this.conversationService = conversationService;
    }

    /**
     * 查询某个会话下的全部消息。
     *
     * <p>接口返回按时间正序排列的消息列表，方便前端直接渲染聊天记录，
     * 无需再次排序。
     *
     * @param sessionId 会话主键
     * @return 当前会话下的完整消息序列
     */
    @GetMapping("/{sessionId}/messages")
    public List<ConversationMessage> listMessages(@PathVariable long sessionId) {
        return conversationService.listMessages(sessionId);
    }

    /**
     * 向指定会话写入一条新消息。
     *
     * <p>当前版本只接受 {@code user} 和 {@code assistant} 两种角色，
     * 这样可以先保障演示链路的数据结构稳定，后续如需增加 {@code system}、
     * {@code tool} 等角色，可在 DTO 和 service 层同步扩展。
     *
     * @param sessionId 会话主键
     * @param request 消息写入请求，包含角色和文本内容
     * @return 落库后的消息对象，含数据库生成的主键和时间戳
     */
    @PostMapping(path = "/{sessionId}/messages", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public ConversationMessage createMessage(
            @PathVariable long sessionId,
            @Valid @RequestBody CreateMessageRequest request) {
        return conversationService.createMessage(sessionId, request.role(), request.content());
    }

    @DeleteMapping("/{sessionId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteSession(@PathVariable long sessionId) {
        conversationService.deleteSession(sessionId);
    }
}
