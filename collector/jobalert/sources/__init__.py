from .alio import AlioSource
from .cleaneye import CleaneyeSource
from .gojobs import GojobsSource
from .gyeongnam import GyeongnamSource
from .saramin import SaraminSource


def all_sources():
    """수집 순서. 하나가 실패해도 다음 것은 계속 실행된다."""
    return [AlioSource(), CleaneyeSource(), GojobsSource(), GyeongnamSource(), SaraminSource()]
