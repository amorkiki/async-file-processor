import { client, TOKEN_KEY } from "@/api/client";
import { type LoginIn, type TokenOut, type RegisterIn, type ChangePwd } from "@/api/schema"

export const login = async (payload: LoginIn): Promise<TokenOut> => {
  const response = await client.post("/auth/login", payload);
  return response.data
}

export const logout = async (): Promise<void> => {
  localStorage.removeItem(TOKEN_KEY)
}

export const registerIn = async (payload: RegisterIn): Promise<{ "id": string }> => {
  const response = await client.post("/auth/register", payload)
  return response.data
}

export const changePassWord = async (payload: ChangePwd): Promise<void> => {
  await client.post("/auth/change-password", payload)
}