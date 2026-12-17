import type { components, paths, operations } from "./types";
export type { components, paths, operations };

export type AdminTaskListResponse = components["schemas"]["AdminTaskListResponse"]
export type AdminTaskOut = components["schemas"]["AdminTaskOut"]
export type TaskOut = components["schemas"]["TaskOut"]
export type TaskCreate = components["schemas"]["TaskCreate"]
export type TaskListResponse = components["schemas"]["TaskListResponse"]
export type TaskStatus = components["schemas"]["TaskStatus"]

export type RegisterIn = components["schemas"]["RegisterIn"]
export type LoginIn = components["schemas"]["LoginIn"]
export type TokenOut = components["schemas"]["TokenOut"]
export type ChangePwd = components["schemas"]["ChangePwd"]
export type CurrentUser = components["schemas"]["ChangePwd"]
export type RoleIn = components["schemas"]["RoleIn"]

export type ErrorOut = components["schemas"]["ErrorOut"]
export type ValidationError = components["schemas"]["ValidationError"]