import unittest
from unittest.mock import patch

try:
    import torch
except ModuleNotFoundError:
    torch = None


if torch is None:

    @unittest.skip("Contract tests require the PyTorch runtime bundled with ComfyUI.")
    class Kling45NodeContractTests(unittest.TestCase):
        def test_comfyui_runtime_is_available(self):
            pass

else:
    from kling_4_5_nodes import (
        Kling45PreviewDraftToVideo,
        Kling45PreviewImageToVideo,
        Kling45PreviewReferenceToVideo,
        Kling45PreviewTextToVideo,
        Kling45KeyframeToVideo,
        Kling45ReferenceToVideo,
        Kling45TextToVideo,
    )


    class Kling45NodeContractTests(unittest.TestCase):
        @patch("kling_4_5_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("kling_4_5_nodes._poll", return_value={"video": "https://video.test/p.mp4"})
        @patch("kling_4_5_nodes._submit", return_value="p-request")
        def test_preview_nodes_use_kling_45_endpoints(self, submit, _poll, _frame):
            with patch.dict("os.environ", {"KLING_MODEL": "kling-4.0-flash"}):
                Kling45PreviewTextToVideo().run("A shot", "480p", 12, "auto", api_key="k")
                self.assertEqual(submit.call_args.args[1], "kling-4.5-text-to-video")
                self.assertEqual(
                    submit.call_args.args[2],
                    {"prompt": "A shot", "duration": 12, "resolution": "480p", "aspect_ratio": "auto"},
                )
                Kling45PreviewImageToVideo().run("1080p", 10, api_key="k", start_image_url="https://i.test/a.jpg")
                self.assertEqual(submit.call_args.args[1], "kling-4.5-image-to-video")
                self.assertEqual(
                    submit.call_args.args[2],
                    {"duration": 10, "resolution": "1080p", "start_image_url": "https://i.test/a.jpg"},
                )
                with self.assertRaises(ValueError):
                    Kling45PreviewImageToVideo().run("1080p", 10, api_key="k")
                Kling45PreviewReferenceToVideo().run("@Image1 waves", "1080p", 10, "auto", api_key="k", image_url_1="https://i.test/a.jpg")
                self.assertEqual(submit.call_args.args[1], "kling-4.5-reference-to-video")
                self.assertEqual(submit.call_args.args[2]["images_list"], ["https://i.test/a.jpg"])
                with self.assertRaises(ValueError):
                    Kling45PreviewReferenceToVideo().run("x", "1080p", 10, "auto", api_key="k")
                Kling45PreviewDraftToVideo().run(" abc ", api_key="k")
                self.assertEqual(submit.call_args.args[1], "kling-4.5-draft-to-video")
                self.assertEqual(submit.call_args.args[2], {"request_id": "abc"})
                with self.assertRaises(ValueError):
                    Kling45PreviewDraftToVideo().run("  ", api_key="k")

        @patch("kling_4_5_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("kling_4_5_nodes._poll", return_value={"video": "https://video.test/t2v.mp4"})
        @patch("kling_4_5_nodes._submit", return_value="t2v-request")
        def test_text_to_video_uses_current_endpoint_and_payload(self, submit, _poll, _frame):
            result = Kling45TextToVideo().run(
                "A cinematic sunrise",
                "9:16",
                "1080p",
                "hdr",
                10,
                api_key="test-key",
            )

            self.assertEqual(result[0], "https://video.test/t2v.mp4")
            key, endpoint, payload = submit.call_args.args
            self.assertEqual(key, "test-key")
            self.assertEqual(endpoint, "kling-4.0-text-to-video")
            self.assertEqual(
                payload,
                {
                    "prompt": "A cinematic sunrise",
                    "aspect_ratio": "9:16",
                    "resolution": "1080p",
                    "dynamic_range": "hdr",
                    "duration": 10,
                },
            )

        @patch("kling_4_5_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("kling_4_5_nodes._poll", return_value={"video": "https://video.test/x.mp4"})
        @patch("kling_4_5_nodes._submit", return_value="override-request")
        def test_model_prefix_is_configurable(self, submit, _poll, _frame):
            with patch.dict("os.environ", {"KLING_MODEL": "kling-4.0-flash"}):
                Kling45TextToVideo().run("A shot", "16:9", "720p", "sdr", 5, api_key="k")
            self.assertEqual(submit.call_args.args[1], "kling-4.0-flash-text-to-video")

        @patch("kling_4_5_nodes._upload_image", return_value="https://image.test/source.jpg")
        @patch("kling_4_5_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("kling_4_5_nodes._poll", return_value={"outputs": ["https://video.test/i2v.mp4"]})
        @patch("kling_4_5_nodes._submit", return_value="i2v-request")
        def test_keyframe_to_video_uploads_first_frame(self, submit, _poll, _frame, upload):
            image = torch.zeros(1, 2, 2, 3)
            Kling45KeyframeToVideo().run(
                "Animate the image",
                "720p",
                "sdr",
                5,
                api_key="test-key",
                image=image,
            )

            upload.assert_called_once_with("test-key", image)
            self.assertEqual(submit.call_args.args[1], "kling-4.0-keyframe-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Animate the image",
                    "image_url": "https://image.test/source.jpg",
                    "resolution": "720p",
                    "dynamic_range": "sdr",
                    "duration": 5,
                },
            )

        @patch("kling_4_5_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("kling_4_5_nodes._poll", return_value={"outputs": ["https://video.test/r2v.mp4"]})
        @patch("kling_4_5_nodes._submit", return_value="r2v-request")
        def test_reference_to_video_uses_images_list_and_videos_list(self, submit, _poll, _frame):
            Kling45ReferenceToVideo().run(
                "Create a cinematic product reveal",
                "auto",
                "720p",
                "sdr",
                15,
                api_key="test-key",
                image_url_1="https://image.test/product.jpg",
                video_url_1="https://video.test/motion.mp4",
                keep_original_sound=True,
            )

            self.assertEqual(submit.call_args.args[0], "test-key")
            self.assertEqual(submit.call_args.args[1], "kling-4.0-reference-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Create a cinematic product reveal",
                    "aspect_ratio": "auto",
                    "resolution": "720p",
                    "dynamic_range": "sdr",
                    "duration": 15,
                    "images_list": ["https://image.test/product.jpg"],
                    "videos_list": ["https://video.test/motion.mp4"],
                    "keep_original_sound": True,
                },
            )

        @patch("kling_4_5_nodes._submit")
        def test_reference_to_video_requires_visual_reference(self, submit):
            with self.assertRaisesRegex(ValueError, "at least one reference IMAGE"):
                Kling45ReferenceToVideo().run(
                    "Create a video",
                    "16:9",
                    "720p",
                    "sdr",
                    5,
                    api_key="test-key",
                )
            submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
