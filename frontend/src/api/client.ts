import axios from "axios";

export const TOKEN_KEY = "token";
export const BASE_URL = "http://127.0.0.1:8000";

// 创建 axios 实例，统一配置
export const client = axios.create({
  baseURL: BASE_URL,
  timeout: 3000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器
client.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem(TOKEN_KEY)
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
)

// 响应拦截器（统一处理错误格式）
client.interceptors.response.use(
  (response) => response,
  (error) => {
    let message = '网络连接失败，请检查后端服务是否启动';
    // 后端返回 { code, message } 或 422 的 detail (将错误信息统一成我们需要的格式)
    const isLoginCall = error.config?.url?.includes("/auth/login");

    if (error.response) {
      const data = error.response.data;
      const status = error.response.status
      if (status === 401 && !isLoginCall) {
        localStorage.removeItem(TOKEN_KEY)
        window.dispatchEvent(new Event("auth:expired")) // 通知 App 切成登录页
      }
      if (data?.message) {
        message = data.message;
      } else if (data?.detail && Array.isArray(data.detail)) {
        message = data.detail.map((d: any) => d.msg).join('; ');
      } else {
        message = `请求失败 (${error.response.status})`;
      }
    } else if (error.request) {
      message = '网络连接失败，请检查后端服务是否启动';
    }
    error.message = message;
    return Promise.reject(error);
  })


