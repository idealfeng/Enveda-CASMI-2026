from fit_train import build_train_forms, fit_train

forms = src / 'forms.parquet'
model = src / 'class1_model.json'
print(build_train_forms(data / 'train.parquet', forms))
fit = fit_train(data / 'train.parquet', forms, src / 'training', model, n=500)
print({k: fit[k] for k in ('molecules', 'features', 'held_identities', 'seconds', 'model_sha256')})
