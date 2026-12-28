"""Selected diagnostic-only B. No restoration entry point; unknown art role stays unknown."""
import residual_profile as B
import numpy as np
B._bootstrap().ocl.setUseOpenCL(False)
B._bootstrap().setNumThreads(1)
def detect_ghost(source,first,support,box,protect,*,permitted=True):
    """Existing review-mask interface. 'permitted' permits a highlight only, never erasure."""
    if type(permitted) not in (bool,np.bool_):raise ValueError('permitted requires bool, not string, number, or None')
    if not all(np.asarray(m).dtype in (np.dtype('bool'),np.dtype('uint8')) for m in (support,protect)):raise ValueError('support/protect must be bool or uint8 masks')
    m,meta=B.detect_ghost(source,first,support,box,protect,permitted=permitted)
    meta.update(role='unverified_text_or_art',role_proof=False,review_only=True,uncertain=True,auto_apply=False,auto_erase=False,restoration_available=False,context_verdict='not_established')
    return m,meta
