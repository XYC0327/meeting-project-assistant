/** Read only explicit participant lists and line-leading speaker labels. */
const metadata = /^(?:会议.*|第[一二三四五六七八九十\d]+场会议.*|时间|日期|地点|主题|形式|议程|背景|内容|目标|结论|摘要|行动项|待确认议题|讨论记录|讨论重点|备注|说明|提示|注意|负责人|截止时间|记录人|记录员|主持人|主持|参会.*|与会.*|出席.*|旁白|全体|大家|问|答|问题|回答|建议|决定|任务|下一步)$/
const roster = /^\s*(?:参会人(?:员)?|参会名单|参会成员|参会者|与会人(?:员)?|与会者|出席人(?:员)?)\s*[:：]\s*(.*)$/u

function cleanName(value: string): string {
  return value.trim().replace(/^[•*\-\d.、\s]+/u, '')
    .replace(/\s*[（(][^()（）]*[)）]\s*$/u, '').trim()
}

function isLabel(value: string): boolean {
  if (!value || metadata.test(value)) return false
  return /^[\p{Script=Han}·]{2,8}$/u.test(value)
    || /^(?:[\p{Script=Latin}][\p{Script=Latin}.'’-]*)(?:\s+[\p{Script=Latin}][\p{Script=Latin}.'’-]*){0,3}$/u.test(value)
    || /^(?:发言人|说话人|Speaker)\s*\d{1,3}$/iu.test(value)
}

export function extractParticipants(source: string): string[] {
  const names: string[] = []
  const seen = new Set<string>()
  const add = (raw: string) => {
    const name = cleanName(raw)
    const key = name.toLocaleLowerCase()
    if (isLabel(name) && !seen.has(key)) { seen.add(key); names.push(name) }
  }
  const lines = source.replace(/\r\n?/g, '\n').split('\n')
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]!.trim()
    const list = line.match(roster)
    if (list) {
      // A roster can continue on the next line, but never consume dialogue.
      const value = list[1] || (lines[i + 1] && !/[:：。！？!?]/u.test(lines[i + 1]!) ? lines[++i]! : '')
      const tokens = value.split(/[、,，;；\t]+/u)
      for (const token of tokens) {
        // Chinese lists also commonly use spaces instead of commas.
        if (/^[\p{Script=Han}\s]+$/u.test(token.trim())) token.trim().split(/\s+/u).forEach(add)
        else add(token)
      }
      continue
    }
    const withoutTime = line.replace(/^\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*/u, '')
    const speaker = withoutTime.match(/^([^:：\n]{1,60})\s*[:：]/u)
    if (speaker) add(speaker[1]!)
  }
  return names
}
