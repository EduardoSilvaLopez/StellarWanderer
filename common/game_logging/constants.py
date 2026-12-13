import logging
from common.paths import LOGS_DIR

LOG_LEVEL = logging.DEBUG
LOG_FORMAT = '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%dT%H:%M:%S'
LOG_DIR = LOGS_DIR
LOG_FILE_NAME = 'stellar_wanderer.log'
LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
LOG_BACKUP_COUNT = 19
HITCH_SECONDS = 0.5  # A frame whose work takes longer is logged as a hang (common.frame_watch):
                     # A freeze, not a normal stutter
GC_SECONDS = 0.5  # A garbage collection longer than this is logged
SLOW_FRAME_SECONDS = 1 / 25  # A mean frame work longer than this (under 25 FPS) is logged as a warning
SLOW_WINDOW_SECONDS = 30.0  # the watched frame work that such a mean covers
