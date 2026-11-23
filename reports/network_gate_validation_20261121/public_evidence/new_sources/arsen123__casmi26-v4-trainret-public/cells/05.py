train_paths = [p for p in INPUT.rglob('train.parquet') if 'enveda' in str(p)]
assert len(train_paths) == 1, train_paths
TRAIN = train_paths[0]
RESULT = WORK / 'cross_library_results.json'
subprocess.run([sys.executable, str(DATA / 'cross_library_audit.py'), '--train', str(TRAIN),
                '--output', str(RESULT), '--molecules', '300'], check=True)
result = json.loads(RESULT.read_text())
reference = json.loads((DATA / 'cross_library_results.json').read_text())
for key in ['protocol', 'scores', 'paired_entropy_minus_cosine', 'limitations']:
    assert result[key] == reference[key], key
print('All aggregate results match the independently repeated local run.')
