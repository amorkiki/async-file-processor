import { useState } from "react"
import type { SubmitEvent } from "react"
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { toast } from 'sonner';


interface LoginFormProps {
  loading: boolean
  onSubmit: (data: { email: string, password: string }) => void | Promise<void>
}

function LoginForm({ onSubmit, loading }: LoginFormProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const handleSubmit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (email.trim() === '' || password.trim() === '') {
      toast.error('用户名或密码不能为空！')
      return
    }
    onSubmit({
      email,
      password
    })
  }

  return (
    <Card className="h-[500px] flex flex-col">
      <CardHeader className="text-center">
        <CardTitle>Login</CardTitle>
      </CardHeader>
      <CardContent className="flex-1 flex flex-col p-6">
        <form onSubmit={handleSubmit} className="flex flex-col flex-1">
          <div className="flex-1 space-y-6">
            <div className="space-y-2" >
              <Label htmlFor="email">用户名</Label>
              <Input
                id="email"
                type="text"
                placeholder="请输入登录邮箱"
                value={email}
                onChange={e => setEmail(e.target.value)}
                disabled={loading}
              />
            </div>
            <div className="space-y-2" >
              <Label htmlFor="password">密码</Label>
              <Input
                id="password"
                type="password"
                placeholder="请输入密码"
                value={password}
                onChange={e => setPassword(e.target.value)}
                disabled={loading}
              />
            </div>

          </div>
          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? '登录中...' : '点击登录'}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}

export default LoginForm
