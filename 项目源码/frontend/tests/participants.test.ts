import test from 'node:test'
import assert from 'node:assert/strict'
import { extractParticipants } from '../src/utils/participants.ts'

test('Chinese transcript speakers are unique and keep first appearance order', () => {
 assert.deepEqual(extractParticipants('会议时间：2026年12月4日\n陈晨：场地确认了吗？\n赵宁：已经确认。\n陈晨：王悦今天请假。\n王悦：收到。'), ['陈晨','赵宁','王悦'])
})
test('explicit roster includes attendees who did not speak', () => {
 assert.deepEqual(extractParticipants('参会人员：陈晨、李航（研发），王悦；赵宁\n陈晨：开始会议。'), ['陈晨','李航','王悦','赵宁'])
})
test('multiline roster, spaces, CRLF and time labels', () => {
 assert.deepEqual(extractParticipants('参会人：\r\n陈晨 李航\r\n[00:01:22] 李航（研发）：可以🙂\r\n00:02 王悦: 收到'), ['陈晨','李航','王悦'])
})
test('English names, speaker IDs and team labels stay literal', () => {
 assert.deepEqual(extractParticipants('Alice Smith: Ready\nBob: OK\nAlice Smith: Thanks\n研发组：收到\nSpeaker 1: Yes'), ['Alice Smith','Bob','研发组','Speaker 1'])
})
test('body mentions and meeting metadata are not participants', () => {
 assert.deepEqual(extractParticipants('会议主题：活动安排\n会议时间：2026-12-04\n会议形式：线下\n记录人：李航\n主持人：开始吧\n备注：王悦可能参加。\n后续请陈晨联系王悦。'), [])
})
test('empty and unlabelled prose produce no guessed participants', () => {
 assert.deepEqual(extractParticipants(''), [])
 assert.deepEqual(extractParticipants('今天讨论了活动安排，陈晨建议延期。'), [])
})
