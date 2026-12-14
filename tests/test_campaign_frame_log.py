import json

import cv2
import numpy as np
from gametool.features.campaign.frame_log import FRAME_LOG_INTERVAL_S, CampaignFrameLog


def test_campaign_frame_log_buffers_at_least_five_fps_until_saved(tmp_path):
    recorder = CampaignFrameLog()
    image = np.full((960, 540, 3), 120, np.uint8)

    for index in range(6):
        recorder.capture(image, index * 0.2)

    assert FRAME_LOG_INTERVAL_S <= 0.2
    assert len(recorder.frames) == 6
    assert not (tmp_path / "deployment_frames").exists()

    folder = recorder.save(tmp_path)

    assert folder is not None
    assert folder.parent == tmp_path / "deployment_frames"
    timeline = [json.loads(line) for line in (folder / "timeline.jsonl").read_text().splitlines()]
    assert len(timeline) == 6
    assert timeline[-1]["elapsed_s"] == 1.0
    assert cv2.imread(str(folder / timeline[0]["frame"])) is not None
