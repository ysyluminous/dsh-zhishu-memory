// 面板穿透（t-20261202-029fb5）：把正文里的 task:/doc:/rule:/idea:/agent:/ask:/run:
// 编码渲染为可点链接，点击交给父组件开详情模态。不引入新路由库，纯文本替换。
import { Typography } from 'antd';

const { Text } = Typography;

// 前缀 + 冒号 + 实体 id（允许字母数字与 . _ - /，覆盖 doc path 与 task/idea/run id）。
// 行尾中文标点、空格、换行不在字符类内，不会被吞进链接。
const REF_RE = /\b(task|doc|rule|idea|agent|ask|run):([A-Za-z0-9][A-Za-z0-9._/-]*)/g;

export default function EntityText({ text, onPick }) {
  if (!text) return null;
  const s = String(text);
  const parts = [];
  let last = 0;
  let m;
  REF_RE.lastIndex = 0;
  while ((m = REF_RE.exec(s)) !== null) {
    if (m.index > last) parts.push(s.slice(last, m.index));
    const [, type, id] = m;
    const token = m[0];
    parts.push(
      <a
        key={`${m.index}-${token}`}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onPick?.({ type, id, label: token });
        }}
        style={{ cursor: 'pointer' }}
        title={`${type} 实体，点击看详情`}
      >
        {token}
      </a>,
    );
    last = m.index + token.length;
  }
  if (last < s.length) parts.push(s.slice(last));
  return <Text style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{parts}</Text>;
}
