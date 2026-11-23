table, rows = core.read_answers(WORK / 'submission.csv')
problems = core.check_answers(table, ORDER)
assert rows == ORDER and not problems, problems[:5]
if IS_RERUN or COMMIT_MODE != 'fast':
    incomplete = FOX.completion_problems()
    assert not incomplete, incomplete
print('submission.csv ready:', len(rows), 'molecules,', sum(len(v) for v in table.values()), 'guesses')

if not IS_RERUN:
    signal.alarm(0)