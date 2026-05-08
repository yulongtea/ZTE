package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * 天气查询执行器。
 *
 * <p>通过 Open-Meteo 免费 API（无需 API Key）获取真实天气数据。
 * 支持参数：
 * - city: 城市名（默认 "北京"）
 * - days: 预报天数（默认 1，最大 7）
 *
 * <p>执行器先通过 Open-Meteo 的 geocoding API 把城市名转为经纬度，
 * 再调用 forecast 接口获取天气信息，返回结构化结果。
 */
@Component
public class WeatherQueryExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "query_weather";
    /**
     * Open-Meteo Geocoding API 基地址。
     */
    private static final String GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search";
    /**
     * Open-Meteo Forecast API 基地址。
     */
    private static final String FORECAST_URL = "https://api.open-meteo.com/v1/forecast";
    /**
     * HTTP 请求超时（秒）。
     */
    private static final int HTTP_TIMEOUT_S = 10;
    /**
     * 最大预报天数。
     */
    private static final int MAX_DAYS = 7;

    /**
     * 日志。
     */
    private static final Logger log = LoggerFactory.getLogger(WeatherQueryExecutor.class);

    /**
     * JSON 映射器。
     */
    private final ObjectMapper objectMapper;
    /**
     * HTTP 客户端（复用）。
     */
    private final HttpClient httpClient;

    /**
     * @param objectMapper JSON 映射器
     */
    public WeatherQueryExecutor(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(HTTP_TIMEOUT_S))
                .build();
    }

    /**
     * @return 当前执行器负责的工具名
     */
    @Override
    public String toolName() {
        return TOOL_NAME;
    }

    /**
     * 执行天气查询。
     *
     * @param request 工具执行请求
     * @return 执行结果与副作用列表
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        JsonNode args = request.tool().args();
        String city = extractArg(args, "city", "北京");
        int days = extractIntArg(args, "days", 1);

        validateArgs(city, days);

        try {
            WeatherGeoResult geo = knownCity(city);
            if (geo == null) {
                geo = geocode(city);
            }
            JsonNode forecast = fetchForecast(geo.latitude(), geo.longitude(), days);

            ObjectNode result = objectMapper.createObjectNode();
            result.put("city", geo.resolvedName());
            result.put("country", geo.country());
            result.put("latitude", geo.latitude());
            result.put("longitude", geo.longitude());
            result.set("forecast", forecast);

            return new ToolExecutionOutcome(
                    result,
                    List.of(new ToolSideEffect("weather_queried", null)));
        } catch (IllegalArgumentException ex) {
            throw ex;
        } catch (Exception ex) {
            log.error("天气查询失败, city={}, days={}: {}", city, days, ex.getMessage(), ex);
            throw new IllegalStateException("天气查询失败: " + ex.getMessage(), ex);
        }
    }

    private WeatherGeoResult knownCity(String city) {
        String normalized = normalizePlaceName(city);
        return switch (normalized) {
            case "北京", "beijing" -> new WeatherGeoResult(39.9042, 116.4074, "北京", "中国");
            case "上海", "shanghai" -> new WeatherGeoResult(31.2304, 121.4737, "上海", "中国");
            case "广州", "guangzhou" -> new WeatherGeoResult(23.1291, 113.2644, "广州", "中国");
            case "深圳", "shenzhen" -> new WeatherGeoResult(22.5431, 114.0579, "深圳", "中国");
            case "杭州", "hangzhou" -> new WeatherGeoResult(30.2741, 120.1551, "杭州", "中国");
            case "南京", "nanjing" -> new WeatherGeoResult(32.0603, 118.7969, "南京", "中国");
            case "成都", "chengdu" -> new WeatherGeoResult(30.5728, 104.0668, "成都", "中国");
            case "重庆", "chongqing" -> new WeatherGeoResult(29.5630, 106.5516, "重庆", "中国");
            case "武汉", "wuhan" -> new WeatherGeoResult(30.5928, 114.3055, "武汉", "中国");
            case "西安", "xian", "xi'an" -> new WeatherGeoResult(34.3416, 108.9398, "西安", "中国");
            default -> null;
        };
    }

    /**
     * 校验参数合法性。
     *
     * @param city 城市名
     * @param days 预报天数
     */
    private void validateArgs(String city, int days) {
        if (city == null || city.isBlank()) {
            throw new IllegalArgumentException("city 参数不能为空");
        }
        if (days < 1 || days > MAX_DAYS) {
            throw new IllegalArgumentException("days 参数必须在 1~" + MAX_DAYS + " 之间");
        }
    }

    /**
     * 调用 Open-Meteo Geocoding API 把城市名解析为经纬度。
     *
     * @param city 城市名
     * @return 地理编码结果
     */
    private WeatherGeoResult geocode(String city) {
        String url = GEOCODING_URL
                + "?name=" + URLEncoder.encode(city, StandardCharsets.UTF_8)
                + "&count=10&language=zh&format=json";

        try {
            HttpRequest httpRequest = HttpRequest.newBuilder()
                    .uri(URI.create(url))
                    .timeout(Duration.ofSeconds(HTTP_TIMEOUT_S))
                    .GET()
                    .build();

            HttpResponse<String> response = httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofString());

            if (response.statusCode() != 200) {
                throw new IllegalStateException("Geocoding API 返回状态码: " + response.statusCode());
            }

            JsonNode root = objectMapper.readTree(response.body());
            JsonNode results = root.get("results");
            if (results == null || !results.isArray() || results.isEmpty()) {
                throw new IllegalArgumentException("找不到城市: " + city);
            }

            JsonNode first = chooseBestGeoCandidate(city, results);
            double latitude = first.path("latitude").asDouble();
            double longitude = first.path("longitude").asDouble();
            String resolvedName = first.path("name").asText(city);
            String country = first.path("country").asText("");

            return new WeatherGeoResult(latitude, longitude, resolvedName, country);
        } catch (IllegalArgumentException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new IllegalStateException("城市地理编码失败: " + ex.getMessage(), ex);
        }
    }

    private JsonNode chooseBestGeoCandidate(String city, JsonNode results) {
        String normalizedCity = normalizePlaceName(city);
        JsonNode best = results.get(0);
        int bestScore = Integer.MIN_VALUE;
        for (JsonNode item : results) {
            String name = normalizePlaceName(item.path("name").asText(""));
            String admin1 = normalizePlaceName(item.path("admin1").asText(""));
            String admin2 = normalizePlaceName(item.path("admin2").asText(""));
            String countryCode = item.path("country_code").asText("");
            int score = 0;
            if (name.equals(normalizedCity)) {
                score += 120;
            } else if (name.contains(normalizedCity) || normalizedCity.contains(name)) {
                score += 50;
            }
            if ("CN".equalsIgnoreCase(countryCode)) {
                score += 80;
            }
            if (admin1.equals(normalizedCity) || admin1.contains(normalizedCity)) {
                score += 70;
            }
            if (admin2.equals(normalizedCity) || admin2.contains(normalizedCity)) {
                score += 30;
            }
            score += Math.min(40, item.path("population").asInt(0) / 500000);
            if (score > bestScore) {
                bestScore = score;
                best = item;
            }
        }
        return best;
    }

    private String normalizePlaceName(String value) {
        return String.valueOf(value == null ? "" : value)
                .replace("市", "")
                .replace("省", "")
                .replace("自治区", "")
                .replace("特别行政区", "")
                .trim()
                .toLowerCase();
    }

    /**
     * 调用 Open-Meteo Forecast API 获取天气预报。
     *
     * @param latitude 纬度
     * @param longitude 经度
     * @param days 预报天数
     * @return 预报 JSON 数组
     */
    private JsonNode fetchForecast(double latitude, double longitude, int days) {
        String url = FORECAST_URL
                + "?latitude=" + latitude
                + "&longitude=" + longitude
                + "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
                + "&timezone=auto"
                + "&forecast_days=" + days;

        try {
            HttpRequest httpRequest = HttpRequest.newBuilder()
                    .uri(URI.create(url))
                    .timeout(Duration.ofSeconds(HTTP_TIMEOUT_S))
                    .GET()
                    .build();

            HttpResponse<String> response = httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofString());

            if (response.statusCode() != 200) {
                throw new IllegalStateException("Forecast API 返回状态码: " + response.statusCode());
            }

            JsonNode root = objectMapper.readTree(response.body());
            JsonNode daily = root.path("daily");
            if (daily.isMissingNode() || daily.isEmpty()) {
                throw new IllegalStateException("Forecast API 未返回有效的天气数据");
            }

            // 把 daily 时间序列转为结构化的逐日预报数组
            JsonNode dates = daily.path("time");
            JsonNode weatherCodes = daily.path("weather_code");
            JsonNode tempMax = daily.path("temperature_2m_max");
            JsonNode tempMin = daily.path("temperature_2m_min");
            JsonNode precipProb = daily.path("precipitation_probability_max");

            ObjectNode forecastResult = objectMapper.createObjectNode();
            forecastResult.set("dates", dates);
            forecastResult.set("weather_codes", weatherCodes);
            forecastResult.set("temperature_max_c", tempMax);
            forecastResult.set("temperature_min_c", tempMin);
            forecastResult.set("precipitation_probability_pct", precipProb);

            return forecastResult;
        } catch (Exception ex) {
            throw new IllegalStateException("天气数据获取失败: " + ex.getMessage(), ex);
        }
    }

    /**
     * 从参数 JSON 中提取字符串值，若不存在则返回默认值。
     */
    private String extractArg(JsonNode args, String key, String defaultValue) {
        if (args != null && args.has(key) && !args.get(key).isNull() && !args.get(key).asText().isBlank()) {
            return args.get(key).asText();
        }
        return defaultValue;
    }

    /**
     * 从参数 JSON 中提取整数值，若不存在则返回默认值。
     */
    private int extractIntArg(JsonNode args, String key, int defaultValue) {
        if (args != null && args.has(key) && !args.get(key).isNull() && args.get(key).isInt()) {
            return args.get(key).asInt();
        }
        return defaultValue;
    }

    /**
     * 地理编码结果。
     *
     * @param latitude 纬度
     * @param longitude 经度
     * @param resolvedName API 返回的标准化城市名
     * @param country 国家
     */
    private record WeatherGeoResult(
            double latitude,
            double longitude,
            String resolvedName,
            String country) {
    }
}
