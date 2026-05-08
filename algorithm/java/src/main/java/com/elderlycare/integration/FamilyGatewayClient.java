package com.elderlycare.integration;

/**
 * 家属消息网关统一接口。
 *
 * <p>当前系统可能同时接入钉钉与飞书网关，因此先抽象出统一消息发送接口。
 * 外层执行器只关心“给家属发送消息”，不关心底层到底走哪一种网关。
 */
public interface FamilyGatewayClient {
    /**
     * 返回当前网关客户端负责的 provider 名称。
     *
     * @return provider 名称，例如 dingtalk、feishu
     */
    String provider();

    /**
     * 发送一条家属消息。
     *
     * @param target 目标标识，可为空；为空时由具体实现决定是否使用默认目标
     * @param message 消息正文
     */
    void sendMessage(String target, String message);
}
