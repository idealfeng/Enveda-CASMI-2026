from validate_train import evaluate_train

for record in evaluate_train(data / 'train.parquet', forms, model, src / 'evaluation'):
    print(json.dumps(record, indent=2))
