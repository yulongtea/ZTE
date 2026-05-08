package com.elderlycare;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * Spring Boot 应用启动入口。
 *
 * <p>该类本身不承载业务逻辑，它的职责只有两个：
 * 1. 作为 Spring Boot 自动配置的主入口，触发组件扫描和容器初始化。
 * 2. 为 Docker 部署、本地调试和 `main.py` 编排提供统一启动点。
 *
 * <p>后续如果项目需要接入额外的模块初始化逻辑，优先放到独立配置类或
 * `CommandLineRunner` 中，而不是堆积到 `main` 方法里，避免启动入口膨胀。
 */
@SpringBootApplication
@EnableScheduling
public class ElderlyCareAgentApplication {
    /**
     * 启动整个养老看护助手后端服务。
     *
     * @param args 启动参数，通常由运行环境传入，当前项目未主动消费这些参数
     */
    public static void main(String[] args) {
        SpringApplication.run(ElderlyCareAgentApplication.class, args);
    }
}
