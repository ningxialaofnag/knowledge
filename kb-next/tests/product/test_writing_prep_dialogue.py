from langbot.pkg.product.writing_prep import ProductWritingPrepService, _dialogue_lines


def test_long_interview_keeps_all_eight_rounds_and_early_constraints():
    rows = []
    for i in range(1, 9):
        rows = ProductWritingPrepService._append_dialogue(rows, 'user', f'第{i}轮约束')
        rows = ProductWritingPrepService._append_dialogue(rows, 'assistant', f'第{i}轮访谈官')
    assert len(rows) == 16
    lines = _dialogue_lines({'dialogue': rows})
    assert lines.splitlines()[0] == '用户：第1轮约束'
    assert '第8轮访谈官' in lines


def test_short_and_legacy_dialogue_display_unchanged():
    rows = [
        {'role': 'user', 'text': '发给谁？'},
        {'role': 'assistant', 'text': '发给本单位。'},
    ]
    assert _dialogue_lines({'dialogue': rows}) == '用户：发给谁？\n访谈官：发给本单位。'
    assert _dialogue_lines({}) == '（还没有问答）'
