"""What was known at a decision, as {name: number}. Unknown = the name is missing, never 0."""
import struct

from indicators import technical

REGIME = "m_regime_"
SKIP = ("ta_bars",)      # how long we have followed the token: it would teach the model our own history


def build(signals=None, flow=None, state=None):
    """signals: indicators.technical.Signals, flow: orderflow.metrics.Metrics, state: makrosit.cvd.State (any may be
    None). In float32, so that XGBoost and the pure Python reader see exactly the same number."""
    x = {k: v for k, v in technical.features(signals, flow).items() if k not in SKIP}
    if state is not None and state.regime is not None:
        x.update({"m_spot_z": state.spot_z, "m_perp_z": state.perp_z, REGIME + state.regime: 1.0})
    return {k: struct.unpack("f", struct.pack("f", v))[0] for k, v in x.items() if v is not None}


def for_source(x, perp_src, wanted):
    """The features without the regime when it comes from another perpetual market than the model's: the two sources
    often name different regimes (makrosit/cvd)."""
    return x if perp_src == wanted else {k: v for k, v in x.items() if not k.startswith("m_")}
