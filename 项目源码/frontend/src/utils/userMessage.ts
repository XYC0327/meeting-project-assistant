// Keep operational detail in service logs; show the user a recovery action.
export function userMessage(message: string): string {
  if (/\.env|API_KEY|ASR_MODEL|ASR_BASE_URL|LLM_MODEL|VOICE_REALTIME|新工程/.test(message)) return '服务暂未就绪，请联系维护人员；已保存的资料会保留。'
  if (/额度|余额|鉴权|模型权限|地域/.test(message)) return 'AI服务暂不可用，请稍后重试或联系维护人员；已保存的资料会保留。'
  return message.replace(/后端服务/g, '服务').replace(/千问ASR/g, '转写服务').replace(/ASR输出/g, '转写结果')
}
