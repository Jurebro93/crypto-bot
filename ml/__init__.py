"""A learned chance that an entry ends in plus, kept NEXT TO the present score of the midcaps (25.12.2026.).

    features.py   order flow + technical indicators + SOL's spot / perpetual regime as one flat dict
    infer.py      the stored model and probability(): pure Python (learn/gbm.py reads the model), nothing to install
    shadow.py     league.db table ml_shadow: one row per decision of the shadow book with the features of that moment,
                  the present score, the score after the macro regime and the model's chance; later the result
    data.py       those rows (and older decisions of the book rebuilt from stored candles) as training data
    train.py      by hand: python3 -m ml.train [--check | --counts]; XGBoost where it is installed
                  (requirements-train.txt, never on the server), otherwise learn/gbm.py. Both write one model format

What a decision is: a row of veliki/sjena with the profile "pravilo" (the live rule's exit); a win: its net return is
above zero. The present score: veliki/prioritet.score.

NOTHING trades by this. ML_OCJENA=1 (the owner's, off) lets the chance change the order in which the DEMO tries its
candidates (real money keeps the score's order, veliki/live._model_order), and even then only a model that has passed
its one trial on later days (train.check). The macro multiplier has no such switch: it is only stored (makrosit/cvd
found no support for it)."""
