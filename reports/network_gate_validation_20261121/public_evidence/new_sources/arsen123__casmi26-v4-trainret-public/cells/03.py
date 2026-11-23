import numpy as np
import pandas as pd
query = prepare([50, 80, 110, 160, 200], [1, .4, .2, .1, .5], precursor=200)
incumbent = prepare([51, 81, 111, 161], [1, .4, .2, .1], precursor=200)
challenger = prepare([50.002, 80.002, 110.002, 160.002], [1, .4, .2, .1], precursor=200)
display(pd.DataFrame(query[:, [0, 2]], columns=['fragment_mz_Da_per_charge', 'relative_intensity_L1']))
scores = {name: pair_score(query, ref) for name, ref in [('incumbent', incumbent), ('challenger', challenger)]}
evidence = aggregate([scores], score_col=0)
order = ['incumbent', 'challenger']
decision = rerank(order, evidence, tau=.95, margin=.05, require_leader_reference=False)
display(pd.DataFrame(scores, index=['entropy_similarity', 'sqrt_cosine', 'matched_peaks']).T)
print('Before:', order, '| After:', decision)
assert decision == ['challenger', 'incumbent']
ambiguous = {'incumbent':(.96,.96,1), 'challenger':(.98,.98,1)}
assert rerank(order, ambiguous, tau=.95, margin=.05, require_leader_reference=False) == order
