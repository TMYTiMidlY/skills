# submodule 与 worktree 的冲突

`git worktree` 让 N 个工作区共享一份 gitdir，而 submodule 的定位字段 `core.worktree` 是那份共享
config 里的**单值**字段，表达不了 N 个——两者装不到一起，这是 git 官方
[把 superproject 多工作区列进 BUGS](https://github.com/git/git/blob/v2.43.0/Documentation/git-worktree.txt#L513-L517)
的根因。

有 submodule 时默认用[独立 clone](workspace.md#shared-clone)。用参考仓库加速克隆时，
通过 `--dissociate` 结束对象借用。以下场景需要检查已有 worktree 的 submodule gitdir：

- 已经存在一个建好的 superproject worktree、必须就地修好
- git 已经报错、submodule 状态错乱，要做诊断和恢复
- 想知道"为什么不能靠小心点绕过"的完整现场

## <a id="core-worktree-hijack"></a>core.worktree 劫持

子模块工作树共用 gitdir 时，`git submodule update` 可能把共享配置里的路径改写到另一个工作区。

主工作区的 submodule 通常使用 `.git/modules/<sub>`。这份 gitdir 是否被某个 worktree
共用，取决于你怎么在那个 worktree 里准备 submodule。**共用发生时**（先用 `git worktree add` 把
`.git/modules/<sub>` 挂到 worktree 的 submodule 路径上，[遗留场景](#legacy-fix)与下表第三步都是这么干的），
`core.worktree` 这个写在共享 config 里的**单值**字段要同时表达主工作区和 worktree 两个位置——
**谁最后写谁赢**，`git submodule update` 就把它改写成**自己所在 worktree** 的路径。

反过来，在 worktree 里**从零** `git submodule update --init`（此前没给该 submodule 建过 worktree）
不触发劫持，git 会另建一份[worktree 私有的 gitdir](#private-gitdir)。

git 2.43.0 实测（main + 嵌套 submodule，另建 worktree `mainwt`）：

| 步骤 | `.git/modules/sub/config` 的 `core.worktree` |
|---|---|
| 基线 | `../../../sub` ✅ |
| `git worktree add`（主仓库） | `../../../sub` ✅ 不变 |
| `submodule foreach 'git worktree add --force'` | `../../../sub` ✅ **不变** |
| `cd mainwt && git submodule update --recursive` | `../../../../../../mainwt/sub` ❌ **被改写** |

后果不止是「串目录」——git 写的还是一条**算错的相对路径**（相对共享 gitdir 多退了两级），
主仓库的 submodule 直接不可访问：

```
$ git -C main/sub rev-parse --show-toplevel
fatal: cannot chdir to '../../../../../../mainwt/sub': No such file or directory
$ git -C main submodule status --recursive
fatal: failed to recurse into submodule 'mid'
```

嵌套 submodule 会**逐层**被改写，层数越深路径错得越多。

### 别指望靠「小心点」绕过

危险的根源不是哪条命令用错了，而是 **worktree 方案下 submodule 的 config 被多个工作区共用**。
同一条 `git submodule update --recursive`：

| 在哪跑 | 它往哪写 `core.worktree` | 后果 |
|---|---|---|
| worktree 内的子模块已挂载共享 gitdir | **主仓库**共享的 `.git/modules/<sub>/config` | 主工作区的 submodule 可能报 `fatal: cannot chdir to ...` |
| 独立 clone 里 | **这个 clone 自己**的 `.git/modules/<sub>/config` | 子模块路径只在该 clone 的配置中更新 |

历史隔离实测：在独立 clone 里跑完这条命令，clone 自己产生了 24 条 `core.worktree`（正常，它有自己的
gitdir），而**主仓库污染 0、`submodule status` 异常 0、`externals/eigen` 照常可读**。

独立 clone 为子模块维护各自的配置。共用 gitdir 时，一个会话运行 `submodule update` 可能影响
另一个会话正在使用的主工作区。Git 初始化或吸收子模块 gitdir 时也会正常写入 `core.worktree`。
诊断以该值是否指向预期目录为准，见[恢复流程](#recover)。
[Git 2.43 写入子模块工作树配置](https://github.com/git/git/blob/v2.43.0/dir.c#L3983-L4013)

## <a id="private-gitdir"></a>worktree 私有的 submodule gitdir

在 worktree 里**从零**跑 `git submodule update --init`（此前没给该 submodule 建过 worktree）时，
git 不复用 `.git/modules/<sub>`，而是新建一份 **worktree 私有的 gitdir**：

```
.git/worktrees/<worktree名>/modules/<submodule路径>
```

worktree 里该 submodule 的 `.git` 文件就指向这里，主仓库的 `.git/modules/<sub>/config` 全程不被写，
`core.worktree` 保持原值——两边互不相干。

实测矩阵（2026-08-01，git 2.43.0，SU2-Quantum 本地副本，11 个 submodule，主工作区先已 init）：

| worktree 由谁建 | worktree 里怎么准备 submodule | 主仓库 `core.worktree` |
|---|---|---|
| `git worktree add` | 直接 `git submodule update --init` | 不变 |
| 第三方 worktree CLI（worktrunk `wt switch -c`） | 直接 `git submodule update --init` | 不变 |
| `git worktree add` | 先 `submodule foreach git worktree add --force`，再 `submodule update --recursive` | **被改写** |
| 第三方 worktree CLI | 同上 | **被改写** |

两条结论：

- **劫持与"谁建 worktree"无关**，只与"worktree 里怎么准备 submodule"有关。第三方 worktree CLI
  底层就是 `git worktree add [-b <分支>] -- <路径>`（读 worktrunk v0.71.0 源码确认），
  既不提供额外保护，也不引入额外风险。
- 被改写那两行的现场与[劫持](#core-worktree-hijack)一节记录的一致：错误相对路径、
  `git -C <sub> rev-parse --show-toplevel` 报 `fatal: cannot chdir to ...`；按[恢复流程](#recover)
  核对受影响的配置路径。历史实测的 11 个异常子模块均恢复可读。

代价与边界：

- 私有 gitdir 让**每个 worktree 各存一份 submodule 对象**。submodule 的 URL 指向本地路径时
  git 会硬链接（实测 pack 文件链接数 = 3，几乎不占额外空间）；**指向远程时是真的各下一份**。
- 只实测了 git 2.43.0 + 非嵌套 submodule 的这条路径。更旧的 git、嵌套 submodule 未验证，
  别据此推广到所有版本。
- 这条路径能用，不等于"有 submodule 就可以放心用 worktree"：并发 session 里任何人在任一
  worktree 跑一次上表第三、四行那种准备方式，全体工作区照样中招——[选型](workspace.md#mechanism-compare)
  推荐独立 clone，因为它为子模块维护自己的配置。



## <a id="force-piles-up"></a>`--force` 累积失效注册

`git worktree add --force` 每跑一次就**新增**一条注册，编号递增（`medi`、`medi1`…`medi6`），
不会复用旧条目。跨 session 反复建 worktree 会一直堆积。

实测某仓库积到 **168 条注册，其中 120 条是失效的**，最老的来自四个月前早已删除的目录。
需要清理时，先核对相关 gitdir 的 `worktree prune --dry-run -v` 输出，再按[恢复流程](#recover)确认范围。

## <a id="foreach-blind-spot"></a>`git submodule foreach --recursive` 的遍历盲区

它只访问**已初始化**的 submodule。深层嵌套 submodule（三、四级）如果在当前工作区没被 `--init`，
`foreach --recursive` 就走不到，基于它的清理会留下盲区。

实测：用 `git submodule foreach --recursive 'git worktree prune'` 清完，仍有 **15 条**失效注册
残留在 3 个未初始化的深层 submodule 里（`CoolProp/externals/msgpack-c/external/boost/predef`
之类）。可从超项目的实际共用 gitdir 查找 `modules` 下的 `worktrees` 注册目录，作为待核对清单。
清理时逐个确认，使用 `git --git-dir=<已核对的子模块 gitdir> worktree prune --dry-run -v` 查看拟清理项。

## <a id="manual-delete"></a>手删 `worktrees/` 会连活注册一起删

见过这样的写法：

```bash
for d in $(find .git/modules -type d -name "worktrees"); do
  trash-put "$d"/* 2>/dev/null || true      # ❌ 无差别删除
done
```

注释写「清失效条目」，实际 `"$d"/*` 把**活的注册一起删了**——正在用的 worktree 当场失去 git 关联。
`git worktree prune` 才做死活判断：它只删「`gitdir` 文件指向的路径已不存在」的注册，活的一个都不碰；
手删做不到这个区分。**能用 `git worktree` 子命令就别手删文件。**

## <a id="no-auto-submodule"></a>worktree 不会自动带上 submodule

主仓库的 worktree **不会**自动为 submodule 建立对应 worktree。目录可能为空。若它已经有
指向共享 gitdir 的 `.git` 文件，应检查实际工作树路径。建完 worktree 用 `git submodule status`
核对初始化和检出状态。

要在 worktree 里填上 submodule，两条路差别很大：**从零** `git submodule update --init`
走[私有 gitdir](#private-gitdir)、不碰主仓库；而对**已经 `git worktree add` 挂过共享 gitdir**
的 submodule 再跑 `git submodule update`，就是[劫持](#core-worktree-hijack)现场。
若共享配置已被改写，先按[恢复流程](#recover)恢复路径。已有子模块工作树需要对齐时，按[遗留场景](#legacy-fix)核对一个路径。

## <a id="legacy-fix"></a>遗留场景：给已有 submodule worktree 对齐版本

已有 worktree 必须就地保留时，只对任务所需且已检出的子模块对齐。可以重建时，采用
[独立 clone](workspace.md#shared-clone)。尚未附着 gitdir 的子模块可按[私有 gitdir](#private-gitdir)
的方式初始化。早期事故的全量 `foreach` 做法只保留在[实测矩阵](#private-gitdir)。

将 `SUPER_WORKTREE` 设为目标超项目 worktree，`SUBMODULE_PATH` 设为经确认的相对路径。
有嵌套时，从外向内逐层处理，以直接包含该 gitlink 的工作树作为本次 `SUPER_WORKTREE`。
先从子模块的 `git worktree list --porcelain` 和 `.git` 指针确认正确的工作树，记录共享配置
里的 `core.worktree` 原值。已有路径劫持时先[修复配置](#recover)。

```bash
super=${SUPER_WORKTREE:?请先确认目标超项目工作树}
sub=${SUBMODULE_PATH:?请先确认子模块相对路径}
IFS= read -r -d '' entry < <(git --literal-pathspecs -C "$super" ls-tree -z HEAD -- "$sub") || exit 1
[[ $entry == "160000 commit "*$'\t'"$sub" ]] || exit 1
oid=${entry%%$'\t'*}
oid=${oid##* }

target=$(cd "$super/$sub" && pwd -P) || exit 1
actual=$(git -C "$target" rev-parse --show-toplevel) || exit 1
test "$actual" = "$target" || exit 1
status=$(git -C "$target" status --porcelain) || exit 1
test -z "$status" || exit 1
git -C "$target" cat-file -e "$oid^{commit}" || exit 1
git -C "$target" checkout --no-recurse-submodules --detach "$oid" || exit 1
```

缺少对象时先确认获准的子模块来源，再获取该提交并重查。目标工作树有草稿时先保存，确认工作区干净后再对齐。
完成后比对目标 `HEAD` 和超项目记录的 SHA，并复查主工作区的子模块路径和共享配置。
使用共享 gitdir 的其他会话仍应避开会改写该配置的更新路径。
[Git 2.43 ls-tree](https://git-scm.com/docs/git-ls-tree/2.43.0)

## <a id="diagnose"></a>动手前的诊断

```bash
cd "${MAIN_REPO:?请先确认主工作区}" || exit 1

# 有哪些 worktree、哪些是活的
git worktree list

# SUBMODULE_GITDIR 取自主工作区中受影响子模块的 .git 指针，并解析为绝对路径
git config -f "${SUBMODULE_GITDIR:?请先确认子模块 gitdir}/config" --get core.worktree
git --git-dir="$SUBMODULE_GITDIR" worktree list --porcelain
git --git-dir="$SUBMODULE_GITDIR" worktree prune --dry-run -v
```

## <a id="recover"></a>恢复流程

1. 对报错的子模块比对主工作区、附属 worktree 的 `.git` 指针与注册。解析 `core.worktree` 的相对值时，
   以包含该配置的 gitdir 为基准。确认异常配置和预期值之前停在诊断步骤。
2. 备份该子模块的 `config` 并暂停对同一配置的并发写入。只对确认受影响的配置运行
   `git config -f "$SUBMODULE_GITDIR/config" core.worktree "$EXPECTED_WORKTREE"`，
   其中 `EXPECTED_WORKTREE` 来自已核实的主工作区。仅当确认原状态没有该项且当前布局支持它缺省时，
   才对该配置撤掉异常的键。
3. 在主工作区和目标 worktree 各自核对 `git rev-parse --show-toplevel` 和超项目的
   `git submodule status -- <path>`。核验失败时恢复备份并继续取证。
4. 失效注册另行处理。先在已确认的 gitdir 查看 `worktree prune --dry-run -v` 的输出，
   确认条目确已失效且获准清理后，才运行同范围的 `worktree prune -v`。
