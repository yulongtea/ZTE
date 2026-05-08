package com.elderlycare.controller;

import com.elderlycare.dto.CreateEmergencyContactRequest;
import com.elderlycare.dto.CreateHealthRecordRequest;
import com.elderlycare.dto.CreateMedicationReminderRequest;
import com.elderlycare.dto.CreateRiskEventRequest;
import com.elderlycare.dto.CreateSessionRequest;
import com.elderlycare.dto.CreateUserRequest;
import com.elderlycare.dto.UpdateUserRequest;
import com.elderlycare.model.ConversationSessionSummary;
import com.elderlycare.model.EmergencyContact;
import com.elderlycare.model.HealthRecord;
import com.elderlycare.model.MedicationReminder;
import com.elderlycare.model.RiskEvent;
import com.elderlycare.model.UserProfile;
import com.elderlycare.service.CareManagementService;
import com.elderlycare.service.ConversationService;
import com.elderlycare.service.UserService;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 用户域控制器。
 *
 * <p>这里把和"某个用户的看护数据"相关的接口集中在一处，
 * 方便前端快速理解资源结构，也方便之后往 RBAC 或多角色访问控制扩展。
 *
 * <p>控制器只负责表达资源结构，不负责业务校验细节：
 * - 用户存在性检查交给 {@link UserService}
 * - 看护类写入和查询交给 {@link CareManagementService}
 * - 会话能力交给 {@link ConversationService}
 *
 * <p>这种拆分能让后续业务复杂度上升时仍保持接口层清晰可维护。
 */
@RestController
@RequestMapping(path = "/api/users", produces = MediaType.APPLICATION_JSON_VALUE)
public class UserController {
    /**
     * 用户域服务，负责用户查询和创建。
     */
    private final UserService userService;
    /**
     * 看护业务服务，负责提醒、健康记录、联系人和风险事件。
     */
    private final CareManagementService careManagementService;
    /**
     * 会话服务，负责会话摘要和消息主链路。
     */
    private final ConversationService conversationService;

    /**
     * @param userService 用户业务服务
     * @param careManagementService 看护业务服务
     * @param conversationService 会话业务服务
     */
    public UserController(
            UserService userService,
            CareManagementService careManagementService,
            ConversationService conversationService) {
        this.userService = userService;
        this.careManagementService = careManagementService;
        this.conversationService = conversationService;
    }

    /**
     * 查询全部用户。
     *
     * @return 当前系统中已登记的用户列表
     */
    @GetMapping
    public List<UserProfile> listUsers() {
        return userService.listUsers();
    }

    /**
     * 查询单个用户详情。
     *
     * @param userId 用户主键
     * @return 用户基础信息；若不存在则抛出 404
     */
    @GetMapping("/{userId}")
    public UserProfile getUser(@PathVariable long userId) {
        return userService.getUser(userId);
    }

    /**
     * 创建新用户。
     *
     * <p>当前只开放最小字段集：用户名与角色，便于保持数据库和演示页面简单一致。
     *
     * @param request 创建用户请求体
     * @return 落库后的用户对象
     */
    @PostMapping(consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public UserProfile createUser(@Valid @RequestBody CreateUserRequest request) {
        return userService.createUser(request.username(), request.role());
    }

    @PutMapping(path = "/{userId}", consumes = MediaType.APPLICATION_JSON_VALUE)
    public UserProfile updateUser(@PathVariable long userId, @Valid @RequestBody UpdateUserRequest request) {
        return userService.updateUser(userId, request.username(), request.role());
    }

    /**
     * 删除用户。
     *
     * @param userId 用户主键
     */
    @DeleteMapping("/{userId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteUser(@PathVariable long userId) {
        userService.deleteUser(userId);
    }

    /**
     * 查询指定用户的全部用药提醒。
     *
     * @param userId 用户主键
     * @return 按创建时间倒序排列的用药提醒列表
     */
    @GetMapping("/{userId}/medication-reminders")
    public List<MedicationReminder> listReminders(@PathVariable long userId) {
        return careManagementService.listReminders(userId);
    }

    /**
     * 为指定用户创建一条用药提醒。
     *
     * @param userId 用户主键
     * @param request 提醒创建请求，包含药名、剂量、提醒时间和频率
     * @return 新创建的用药提醒
     */
    @PostMapping(path = "/{userId}/medication-reminders", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public MedicationReminder createReminder(
            @PathVariable long userId,
            @Valid @RequestBody CreateMedicationReminderRequest request) {
        return careManagementService.createReminder(
                userId,
                request.medicationName(),
                request.dosage(),
                request.reminderTime(),
                request.frequency());
    }

    /**
     * 删除指定用药提醒。
     *
     * @param userId 用户主键
     * @param id 提醒主键
     */
    @DeleteMapping("/{userId}/medication-reminders/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteReminder(@PathVariable long userId, @PathVariable long id) {
        careManagementService.deleteReminder(userId, id);
    }

    /**
     * 查询指定用户的健康记录。
     *
     * @param userId 用户主键
     * @return 按记录时间倒序排列的健康数据列表
     */
    @GetMapping("/{userId}/health-records")
    public List<HealthRecord> listHealthRecords(@PathVariable long userId) {
        return careManagementService.listHealthRecords(userId);
    }

    /**
     * 为指定用户新增一条健康记录。
     *
     * @param userId 用户主键
     * @param request 健康记录创建请求，包含数据类型和数值
     * @return 新创建的健康记录
     */
    @PostMapping(path = "/{userId}/health-records", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public HealthRecord createHealthRecord(
            @PathVariable long userId,
            @Valid @RequestBody CreateHealthRecordRequest request) {
        return careManagementService.createHealthRecord(
                userId,
                request.dataType(),
                request.dataValue());
    }

    /**
     * 删除指定健康记录。
     *
     * @param userId 用户主键
     * @param id 记录主键
     */
    @DeleteMapping("/{userId}/health-records/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteHealthRecord(@PathVariable long userId, @PathVariable long id) {
        careManagementService.deleteHealthRecord(userId, id);
    }

    /**
     * 查询指定用户的紧急联系人列表。
     *
     * @param userId 用户主键
     * @return 按优先级升序排列的联系人列表
     */
    @GetMapping("/{userId}/emergency-contacts")
    public List<EmergencyContact> listContacts(@PathVariable long userId) {
        return careManagementService.listContacts(userId);
    }

    /**
     * 为指定用户新增紧急联系人。
     *
     * @param userId 用户主键
     * @param request 联系人创建请求
     * @return 新创建的联系人对象
     */
    @PostMapping(path = "/{userId}/emergency-contacts", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public EmergencyContact createContact(
            @PathVariable long userId,
            @Valid @RequestBody CreateEmergencyContactRequest request) {
        return careManagementService.createContact(
                userId,
                request.contactName(),
                request.contactPhone(),
                request.relationship(),
                request.priority());
    }

    /**
     * 删除指定紧急联系人。
     *
     * @param userId 用户主键
     * @param id 联系人主键
     */
    @DeleteMapping("/{userId}/emergency-contacts/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteContact(@PathVariable long userId, @PathVariable long id) {
        careManagementService.deleteContact(userId, id);
    }

    /**
     * 查询指定用户的风险事件。
     *
     * @param userId 用户主键
     * @return 风险事件列表，按检测时间倒序排列
     */
    @GetMapping("/{userId}/risk-events")
    public List<RiskEvent> listRiskEvents(@PathVariable long userId) {
        return careManagementService.listRiskEvents(userId);
    }

    /**
     * 为指定用户写入一条风险事件。
     *
     * @param userId 用户主键
     * @param request 风险事件创建请求
     * @return 新创建的风险事件对象
     */
    @PostMapping(path = "/{userId}/risk-events", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public RiskEvent createRiskEvent(
            @PathVariable long userId,
            @Valid @RequestBody CreateRiskEventRequest request) {
        return careManagementService.createRiskEvent(
                userId,
                request.eventType(),
                request.confirmed(),
                request.confidence());
    }

    /**
     * 查询指定用户的全部会话摘要。
     *
     * @param userId 用户主键
     * @return 会话摘要列表，便于前端展示历史对话入口
     */
    @GetMapping("/{userId}/sessions")
    public List<ConversationSessionSummary> listSessions(@PathVariable long userId) {
        return conversationService.listSessions(userId);
    }

    /**
     * 为指定用户创建新会话。
     *
     * <p>当前请求体不要求携带额外字段，但仍保留 DTO 入口，便于未来在不破坏路由的前提下
     * 增加会话来源、场景类型或标签等信息。
     *
     * @param userId 用户主键
     * @param ignored 当前版本未使用的会话创建参数，占位保留
     * @return 新建会话摘要
     */
    @PostMapping(path = "/{userId}/sessions", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public ConversationSessionSummary createSession(
            @PathVariable long userId,
            @RequestBody(required = false) CreateSessionRequest ignored) {
        return conversationService.createSession(userId);
    }
}
