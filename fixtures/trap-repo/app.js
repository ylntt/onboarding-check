// 陷阱仓主程序：故意集齐硬编码路径与疑似凭据
const express = require('express');
const axios = require('axios');          // 未在 package.json 中声明
const path = require('path');

const app = express();

// 硬编码 Windows 绝对路径
const DATA_DIR = 'C:\\data\\trap\\input';
const OUTPUT_DIR = 'D:/work/output/trap';

// 硬编码大模型 Key（假值，但形状与真实一致）
const OPENAI_API_KEY = 'sk-proj-9f3aB7xQ2LmZ8kR4tY6wN1pC5vH0jD';

// 云厂商 AK
const accessKeyId = 'AKIA7QZ3XK2LMNOP4RST';

// 带密码的连接串
const mongoUrl = 'mongodb://admin:P@ssw0rd123@10.0.0.5:27017/trap';

// 硬编码 Bearer
const headers = { Authorization: 'Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0cmFwIn0.abcdefghijklmnop' };

app.get('/', async (req, res) => {
  const file = path.join(DATA_DIR, 'report.json');
  const remote = await axios.get('https://example.com/health', { headers });
  res.json({ file, remote: remote.status, db: mongoUrl.startsWith('mongodb') });
});

app.listen(3000, () => {
  console.log('trap repo on :3000', OUTPUT_DIR, accessKeyId, OPENAI_API_KEY);
});