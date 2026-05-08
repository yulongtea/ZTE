package com.elderlycare.service;

import com.elderlycare.model.ConversationMessage;
import com.elderlycare.model.ConversationSessionSummary;
import com.elderlycare.repository.ConversationRepository;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 对话服务。
 *
 * <p>当前先提供最基础的会话建立与消息落库能力，
 * 让项目可以快速具备“多轮对话与状态保持”的最小数据支撑。
 *
 * <p>该服务暂不直接调用模型推理接口，它只负责对话数据面的稳定性：
 * - 创建会话
 * - 查询历史会话摘要
 * - 查询消息历史
 * - 新增消息
 *
 * <p>后续如果接入真正的智能体编排，可以在这里外扩“写入用户消息 -> 调用模型 ->
 * 写回 assistant 消息”的完整链路。
 */
@Service
public class ConversationService {
    /**
     * 用户服务，用于保证会话归属用户存在。
     */
    private final UserService userService;
    /**
     * 会话仓储，负责会话和消息的数据库读写。
     */
    private final ConversationRepository conversationRepository;
    private final RagService ragService;

    /**
     * @param userService 用户服务
     * @param conversationRepository 对话仓储
     */
    public ConversationService(
            UserService userService,
            ConversationRepository conversationRepository,
            RagService ragService) {
        this.userService = userService;
        this.conversationRepository = conversationRepository;
        this.ragService = ragService;
    }

    /**
     * 查询用户历史会话摘要。
     *
     * @param userId 用户主键
     * @return 会话摘要列表
     */
    public List<ConversationSessionSummary> listSessions(long userId) {
        userService.getUser(userId);
        return conversationRepository.findSessionsByUserId(userId);
    }

    /**
     * 为指定用户创建新会话。
     *
     * @param userId 用户主键
     * @return 新会话摘要
     */
    public ConversationSessionSummary createSession(long userId) {
        userService.getUser(userId);
        return conversationRepository.createSession(userId);
    }

    /**
     * 查询指定会话下的全部消息。
     *
     * @param sessionId 会话主键
     * @return 消息列表
     */
    public List<ConversationMessage> listMessages(long sessionId) {
        return conversationRepository.findMessagesBySessionId(sessionId);
    }

    /**
     * 为指定会话写入一条消息。
     *
     * @param sessionId 会话主键
     * @param role 消息角色
     * @param content 消息正文
     * @return 新建消息
     */
    public ConversationMessage createMessage(long sessionId, String role, String content) {
        ConversationMessage message = conversationRepository.createMessage(sessionId, role, content);
        ragService.onConversationMessageCreated(sessionId, message);
        return message;
    }

    public void deleteSession(long sessionId) {
        deleteSession(sessionId, null);
    }
    /**
     * 删除指定会话及其全部消息。
     * 只有会话归属用户或管理员可以执行（可根据业务需求调整权限）。
     *
     * @param sessionId 会话主键
     * @param requesterUserId 执行删除操作的用户 ID（可空，表示跳过权限）
     */
    @Transactional
    public void deleteSession(long sessionId, Long requesterUserId) {
        // 1. 校验会话存在，并获取归属用户
        long ownerUserId = conversationRepository.findUserIdBySessionId(sessionId);
        if (ownerUserId == 0) {
            throw new IllegalArgumentException("会话不存在: " + sessionId);
        }

        // 2. 权限检查（可选）：只有会话主人或管理员（或允许任意用户删除）
        // 这里示例为简单跳过，如需严格权限，可增加判断
        // if (requesterUserId != null && requesterUserId != ownerUserId && !isAdmin(requesterUserId)) {
        //     throw new AccessDeniedException("无权限删除该会话");
        // }

        // 3. 先删除子表消息，再删主表会话
        conversationRepository.deleteMessagesBySessionId(sessionId);
        conversationRepository.deleteSessionById(sessionId);
    }
}
