import shutil
import chemistry
import extract
import mi
import rank
from inference_inputs import prepare_inference
from predict import predict

out = src / 'test_predictions'
info = prepare_inference(data / 'train.parquet', data / 'test.parquet', forms, out)
coverage = predict(out, data / 'sample_submission.csv')
extract.run(out, out / 'features.parquet')
features = pq.read_table(out / 'features.parquet')
if len(features):
    chemistry.extract(out, forms)
    mi.extract(out, forms)
    ranked = rank.predict(features, json.loads(model.read_text()),
                          pq.read_table(out / 'chemistry.parquet'), pq.read_table(out / 'mi.parquet'))
else:
    ranked = pa.table({'query_id': [], 'candidate_id': [], 'baseline_rank': [], 'rank': [], 'score': []})
stats = reorder(out / 'submission.csv', pq.read_table(out / 'evidence.parquet'), ranked, out)
shutil.copyfile(out / 'submission.csv', work / 'submission.csv')
assert stats['molecules'] == info['query_molecules']
print({'submitted_molecules': stats['molecules'], 'candidate_structures': stats['candidates'],
       'changed_first': stats['changed_first'], 'search_outcomes': coverage['molecules_by_reason']})
os.chdir(work)
scratch.cleanup()
