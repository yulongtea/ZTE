package com.elderlycare.service;

import com.elderlycare.exception.ResourceNotFoundException;
import com.elderlycare.model.UserProfile;
import com.elderlycare.repository.UserRepository;
import java.util.List;
import org.springframework.stereotype.Service;

/**
 * 用户服务。
 *
 * <p>service 层的职责是承接“业务语义”而不是 SQL：
 * - controller 不需要知道数据怎么存
 * - repository 不负责业务校验和存在性检查
 *
 * <p>当前用户域能力非常精简，但仍保留独立 service 层，
 * 是为了给后续角色权限、用户状态校验和资料扩展预留稳定位置。
 */
@Service
public class UserService {
    /**
     * 用户数据仓储。
     */
    private final UserRepository userRepository;

    /**
     * @param userRepository 用户仓储
     */
    public UserService(UserRepository userRepository) {
        this.userRepository = userRepository;
    }

    /**
     * 查询全部用户。
     *
     * @return 用户列表
     */
    public List<UserProfile> listUsers() {
        return userRepository.findAll();
    }

    /**
     * 查询单个用户。
     *
     * <p>如果用户不存在，会统一抛出 {@link ResourceNotFoundException}，
     * 再由全局异常处理器转换成标准 404 响应。
     *
     * @param userId 用户主键
     * @return 用户对象
     */
    public UserProfile getUser(long userId) {
        return userRepository.findById(userId)
                .orElseThrow(() -> new ResourceNotFoundException("用户不存在: " + userId));
    }

    /**
     * 创建用户。
     *
     * @param username 用户名
     * @param role 用户角色
     * @return 新建用户
     */
    public UserProfile createUser(String username, String role) {
        return userRepository.create(username, normalizeRole(role));
    }

    public UserProfile updateUser(long userId, String username, String role) {
        int affected = userRepository.update(userId, username, normalizeRole(role));
        if (affected == 0) {
            throw new ResourceNotFoundException("用户不存在: " + userId);
        }
        return getUser(userId);
    }

    /**
     * 删除用户。
     *
     * <p>先确认用户存在，再执行删除。若用户不存在，由 {@link ResourceNotFoundException} 转为 404。
     *
     * @param userId 用户主键
     */
    public void deleteUser(long userId) {
        getUser(userId);
        userRepository.deleteById(userId);
    }

    private String normalizeRole(String role) {
        String value = String.valueOf(role == null ? "" : role).trim().toLowerCase();
        if ("elder".equals(value)) {
            return "elderly";
        }
        if (!value.equals("elderly") && !value.equals("family") && !value.equals("admin")) {
            throw new IllegalArgumentException("role 只允许 elderly、family 或 admin");
        }
        return value;
    }
}
