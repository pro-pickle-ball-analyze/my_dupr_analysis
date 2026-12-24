#!/usr/bin/env bash
# 輸出 issue 內文與討論串（Markdown），供 agent 閱讀。
# 只收錄 repo 擁有者與 github-actions[bot]（agent 自己）的留言：repo 是公開的，其他人的留言不能成為 agent 的指令。
# 用法：GH_REPO=owner/repo OWNER=owner issue_discussion.sh <issue 編號>
set -euo pipefail
number=$1

gh api "repos/$GH_REPO/issues/$number" |
  jq -r '"# Issue #\(.number)：\(.title)\n\n\(.body // "（沒有內文）")\n"'
gh api --paginate "repos/$GH_REPO/issues/$number/comments?per_page=100" |
  jq -r --arg owner "$OWNER" '
    .[] | select(.user.login == $owner or .user.login == "github-actions[bot]")
    | "\n---\n## \(if .user.login == $owner then "擁有者" else "agent" end) 留言（\(.created_at)）\n\n\(.body)\n"'
