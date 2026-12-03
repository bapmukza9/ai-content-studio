"""유료 이미지 모델 목록"""
DEFAULT_MODEL = 'gpt-image-2.5-flare'
MODELS = {'gpt-image-2.5-flare', 'gpt-image-2.5-sunburst'}


def validate(model):
    if not isinstance(model, str) or model not in MODELS:
        raise ValueError('유료 이미지 모델을 다시 선택하세요.')
    return model
