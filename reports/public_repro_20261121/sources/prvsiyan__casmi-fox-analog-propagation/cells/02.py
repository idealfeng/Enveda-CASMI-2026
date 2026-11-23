# Fox CASMI run switches. Everything not named here keeps the value its stage module documents.
COMMIT_MODE = 'smoke'   # 'fast': the commit run skips the long pipeline; the scoring rerun always runs every stage
FOX_PLAN = dict(
    fragment_check=True, mass_rules=True, network=True, apex=True, fr_tail=True, p5_tail=True,
    finish=True,            # our metric-exact clean-up and top-up (foxnet/finish.py)
    fill_respects_keys=False,  # final-layer fill skips identities already listed
)