#!/usr/bin/env bash

set -u

status=0

# v0.2 (PG 迁移) 起本仓数据库为 PostgreSQL——MySQL 分支已于 F5b 移除。
if command -v pg_isready >/dev/null 2>&1 && pg_isready -q >/dev/null 2>&1; then
  echo "PostgreSQL: available"
else
  echo "PostgreSQL: unavailable"
  echo "Start with: brew services start postgresql"
  status=1
fi

if command -v redis-cli >/dev/null 2>&1 && [ "$(redis-cli ping 2>/dev/null)" = "PONG" ]; then
  echo "Redis: available"
else
  echo "Redis: unavailable"
  echo "Start with: brew services start redis"
  status=1
fi

exit "$status"
