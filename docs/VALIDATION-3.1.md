# Avatar Studio 3.1 validation

Validation date: 2026-08-26  
Hardware: NVIDIA GeForce RTX 3060 12 GB  
Pipeline: F5-TTS v1 Base → EchoMimicV3 Flash → MuseTalk 1.5

## Real generation checks

Two complete local samples were generated from an existing ten-second portrait reference. The tests used the same installed models and backend as the desktop application, not a mocked renderer.

### Studio motion sample

- Final duration: 8.066 seconds
- Video: H.264, 720 × 1280, 30 fps
- Audio: AAC, 48 kHz mono
- Voice pacing: 25 English words; raw F5-TTS duration 6.08 seconds; automatically normalised to 8.107 seconds (185.03 WPM)
- EchoMimicV3: 512 resolution, 12 inference steps, five overlapped chunks
- Result: identity and hand position stayed stable across the sample; MuseTalk lip refinement completed normally

### Automatic-reference and hidden-hand sample

- Final duration: 5.600 seconds
- Automatic reference selection chose a clear, pleasant frame near 9.1 seconds instead of the previous fixed 0.5-second angry/open-mouth frame
- Chinese motion instructions were expanded into English model controls
- Hidden-hand safety mode kept both hands outside the frame while retaining head, shoulder and upper-body motion
- EchoMimicV3: 512 resolution, 8 inference steps, four overlapped chunks
- Result: stable identity, forward eye contact, natural mouth motion and no generated fingers

## Chunk-boundary measurement

Consecutive-frame structural similarity was measured on the 30 fps AI motion previews. Higher values mean a smaller visual discontinuity.

| Sample | Chunk boundary SSIM values |
| --- | --- |
| 3.0 direct concatenation | 0.9556, 0.9548, 0.9710, 0.9537 |
| 3.1 Studio overlap | 0.9890, 0.9925, 0.9903, 0.9961 |
| 3.1 automatic-reference overlap | 0.9938, 0.9949, 0.9916 |

Version 3.1 uses eight aligned overlap frames, pixel crossfading, one base seed and the original identity image as the CLIP reference for every chunk. The test confirms that the old periodic hard-cut discontinuity is no longer present at chunk boundaries.

## Scope

Motion descriptions are semantic controls for the local EchoMimicV3 model. They can express posture, pace, nods, pauses, emphasis, arm movement and return-to-rest behaviour, but they are not frame-perfect choreography. Avatar Studio remains a local open-source workflow and does not claim feature or model parity with HeyGen Avatar IV/V.
