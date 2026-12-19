# 智枢记忆 · 前端（Vite 构建 + nginx 托管）
#
# 两段构建：node 只用来打包，最终镜像里没有 node_modules。
# 前端只跟 /console/api/* 说话，跨域和端口都在 nginx 这一层收口。
FROM node:22-alpine AS build

WORKDIR /panel

# 先只拷依赖清单：依赖没变时这层能复用缓存
COPY panel/package.json panel/package-lock.json* ./
RUN npm ci || npm install

COPY panel/ ./

# 手机配对出码（C2）：面板上的「手机接入」卡用这个地址拼 zhishu://mem/add 配对串。
# 构建期注入 VITE_ 前缀变量，vite 会把它挂到 import.meta.env 上；
# 留空时前端回退到「当前站点地址」（面板与 /console/api 同源反代）。
# compose 里想启用就传 build.args：VITE_PANEL_PUBLIC_BASE_URL=${PANEL_PUBLIC_BASE_URL:-}
ARG VITE_PANEL_PUBLIC_BASE_URL=""
ENV VITE_PANEL_PUBLIC_BASE_URL=$VITE_PANEL_PUBLIC_BASE_URL

RUN npm run build

FROM nginx:1.27-alpine

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /panel/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/healthz >/dev/null || exit 1
