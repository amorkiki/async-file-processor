// src/App.tsx
import { useEffect, useState } from "react"
import { TOKEN_KEY } from "@/api/client"
import { login } from "@/api/auth"
import { toast } from 'sonner';

import LoginForm from "@/components/LoginForm"
import Dashboard from "@/components/DashboardCard";


export default function App() {

  const [token, setToken] = useState<string | null>(localStorage.getItem(TOKEN_KEY))
  const [loginLoading, setLoginLoading] = useState<boolean>(false)

  const handleLogin = async (data: { email: string, password: string }) => {
    setLoginLoading(true)
    try {
      const response = await login(data);
      localStorage.setItem(TOKEN_KEY, response.access_token)
      setToken(response.access_token)
    } catch (e) {
      toast.error(e.message || '登录失败')
    } finally {
      setLoginLoading(false)
    }
  }

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
  }

  useEffect(() => {
    const onExpired = () => setToken(null)
    window.addEventListener("auth:expired", onExpired)
    return () => window.removeEventListener("auth:expired", onExpired)
  }, [])

  if (!token) return <LoginForm onSubmit={handleLogin} loading={loginLoading} />
  else return <Dashboard onLogout={handleLogout} />
}

