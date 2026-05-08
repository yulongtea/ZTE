package com.elderlycare.exception;

/**
 * 统一的资源不存在异常。
 *
 * <p>service 层抛出该异常后，交给全局异常处理器转成标准 404 响应，
 * 这样 controller 可以保持简洁，不需要在每个接口里重复写样板错误处理。
 */
public class ResourceNotFoundException extends RuntimeException {
    /**
     * @param message 资源不存在时返回给调用方的错误消息
     */
    public ResourceNotFoundException(String message) {
        super(message);
    }
}
