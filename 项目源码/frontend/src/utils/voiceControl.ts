// Only complete, unquoted control utterances are acted on. Partial ASR is never used.
export function voiceControlIntent(text:string):'end'|'interrupt'|null {
 if(!text||text.length>100)return null
 const clean=text.replace(/[\s，。！？,.!?、；;：:]/g,'')
 const polite='(?:好的|好了|好吧|好|嗯|谢谢你|谢谢|可以|那就|那|行|请|麻烦你|你先|你可以|我们|咱们|现在|今天|先)*'
 const end='(?:(?:结束|停止|退出|关闭)(?:本次|这次|当前)?(?:的)?(?:语音)?(?:对话|会话|聊天|通话)|结束|不聊了|关闭麦克风|停止收音|挂断|(?:就)?(?:先)?这样|(?:今天)?(?:就)?(?:说|聊)?到这(?:里|儿)|到此为止|(?:我们)?下次再聊|再见|拜拜)(?:吧|了)?'
 const stop='(?:不要说了|不要再说了|别再说了|先别说了|不用说了|别说了|先停一下|停一下|暂停播报|停止播报|停止回答|等一下)'
 if(new RegExp('^'+polite+'(?:(?:'+stop+')?'+end+'(?:谢谢你|谢谢)?){1,3}$').test(clean))return 'end'
 if(new RegExp('^'+polite+stop+'(?:吧)?$').test(clean))return 'interrupt'
 return null
}
