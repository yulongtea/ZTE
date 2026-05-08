package com.elderlycare.controller;

import com.elderlycare.model.DashboardSnapshot;
import com.elderlycare.service.DashboardService;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 仪表盘控制器。
 *
 * <p>该接口主要服务前端首页与演示页面。它把多个领域的数据聚合成一份
 * “首屏可直接消费”的视图对象，减少前端在初始渲染阶段需要并发请求的接口数量。
 *
 * <p>这里故意只保留只读能力，因为首页更多承担概览展示和答辩演示功能，
 * 不适合塞入写操作。
 */
@RestController
@RequestMapping(path = "/api/dashboard", produces = MediaType.APPLICATION_JSON_VALUE)
public class DashboardController {
    /**
     * 首页聚合服务，负责组装用户、提醒、风险事件和模型健康状态。
     */
    private final DashboardService dashboardService;

    /**
     * @param dashboardService 首页概览数据聚合服务
     */
    public DashboardController(DashboardService dashboardService) {
        this.dashboardService = dashboardService;
    }

    /**
     * 获取前端首页所需的一次性聚合快照。
     *
     * @return 包含统计卡片数据、最新业务记录和模型服务状态的首页快照
     */
    @GetMapping
    public DashboardSnapshot getDashboard() {
        return dashboardService.getSnapshot();
    }
}
