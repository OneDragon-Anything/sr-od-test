"""操作单元调用栈:快照顺序与出栈规则。

出处:docs/develop/one_dragon/modules/operation.md 调用栈一节。
"""
from one_dragon.base.operation.op_stack import OpStack


def test_snapshot_lists_outer_to_inner_and_is_a_copy():
    """snapshot 顺序是外层在前、里层在后;返回的是拷贝,清空它不影响栈。"""
    stack = OpStack()
    outer = object()
    inner = object()
    stack.push(outer)
    stack.push(inner)

    snapshot = stack.snapshot()
    assert [frame.op for frame in snapshot] == [outer, inner]

    snapshot.clear()
    assert [frame.op for frame in stack.snapshot()] == [outer, inner]


def test_pop_removes_self_even_when_not_on_top():
    """栈顶不是自己时删掉自己、压在它上面的层不动;栈里没有自己时栈不变。"""
    stack = OpStack()
    first = object()
    second = object()
    stack.push(first)
    stack.push(second)

    stack.pop(first)
    assert [frame.op for frame in stack.snapshot()] == [second]

    stranger = object()
    stack.pop(stranger)
    assert [frame.op for frame in stack.snapshot()] == [second]
