import { api } from './client'

export interface AboutInfo {
  version: string
  ai_model: string
}

export const aboutApi = {
  get: () => api.get<AboutInfo>('/about'),
}
