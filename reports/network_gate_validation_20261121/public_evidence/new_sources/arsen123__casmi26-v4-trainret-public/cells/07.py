table=[]
for method, scores in result['scores'].items():
    table.append({'method':method, 'MRR@25 (higher better)':scores['mrr25'],
        'top1_fraction':scores['top1'], 'confident_calls':scores['gate_fires'],
        'correct_calls':scores['gate_correct'],
        'false_calls_without_truth':scores['reference_removed_false_gate_fires']})
display(pd.DataFrame(table))
print('Paired entropy minus cosine:', result['paired_entropy_minus_cosine'])
display(pd.DataFrame([
    {'experiment':'Multi-engine parent', 'evaluation':'Kaggle public', 'MRR@25':.495},
    {'experiment':'Parent + conservative entropy gate', 'evaluation':'Kaggle public', 'MRR@25':.495},
]))
