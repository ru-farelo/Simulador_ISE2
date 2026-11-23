import { api } from './client'
import type { ReadingExam, ReadingExamResult, ReadingExamSubmission } from '../types/reading'

export const readingApi = {
  getExam: () => api.get<ReadingExam>('/reading/exam'),
  submit: (submission: ReadingExamSubmission) => api.post<ReadingExamResult>('/reading/submit', submission),
}
