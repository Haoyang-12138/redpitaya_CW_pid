# CW02 Register Reference
Board: STEMlab 125-14 / xc7z010clg400-1. Firmware: v0.2.2 OUT1. ABI: `0x43573241`.
Base: `0x40700000`. Mapping: `0x1000` bytes. Access: aligned 32-bit little-endian MMIO.
ADC clock: 125 MHz. Timestamp and latency units: 8 ns. Signed16 register reads are sign-extended to 32 bits.
RW = read/write; RO = read-only; W1P = write-one command pulse, reads zero. Unimplemented offsets read zero; writes are ignored.

## Registers

| Offset | Name | Access | Value type | Reset | Definition / units |
|---|---|---|---|---|---|
| `0x000` | CONTROL | RW | u3 | 0 | Averaging, feedback and manual HOLD enables. |
| `0x004` | COMMAND | W1P | u2 | 0 | Write-one command pulses; reads zero. |
| `0x008` | STATUS | RO | u17 | Dynamic | Live status and sticky event flags. |
| `0x00C` | VERSION | RO | u32 | 0x43573241 | Fixed ABI identifier; identical for v0.2.1 and v0.2.2. |
| `0x010` | CAPABILITIES | RO | u32 | 0x1ff | Fixed value 0x000001FF; individual bit meanings are not defined in RTL. |
| `0x014` | AVG_LENGTH | RW | u15 | 1024 | ADC block length. Valid lengths: powers of two from 16 to 16384. |
| `0x018` | MEAN_ADC_COUNTS | RO | s32 | 0 | Latest raw block mean; arithmetic right-shift rounding toward negative infinity. |
| `0x01C` | UPDATE_COUNT | RO | u32 | 0 | Raw block-mean event count, modulo 2^32; continues during HOLD. |
| `0x020` | LAST_UPDATE_TIMESTAMP_LO | RO | u32 | 0 | Latest raw block-mean timestamp, bits 31:0. |
| `0x024` | LAST_UPDATE_TIMESTAMP_HI | RO | u32 | 0 | Latest raw block-mean timestamp, bits 63:32. |
| `0x028` | TARGET | RW | s32 | 0 | ADC target; full signed32 value is stored by hardware. |
| `0x02C` | ERROR | RO | s32 | 0 | Latest committed PI error: target minus filtered ADC. |
| `0x030` | KP_Q16 | RW | s32 | 32768 | Signed proportional gain with 16 fractional bits. |
| `0x034` | KI_Q31_PER_UPDATE | RW | s32 | 0 | Signed integral gain per PI update with 31 fractional bits. |
| `0x038` | P_TERM | RO | s32 | 0 | Latest committed proportional term in DAC counts. |
| `0x03C` | I_TERM | RO | s32 | 0 | Latest committed integral term in DAC counts; internal accumulator retains 31 fractional bits. |
| `0x040` | BASE_OUT1 | RW | s16 | 0 | Base DAC command; low 16 bits stored. |
| `0x044` | CORRECTION | RO | s16 | 0 | Latest committed signed correction. |
| `0x048` | EFFECTIVE_OUT1 | RO | s16 | 0 | Committed, clamped DAC command; not a voltage measurement. |
| `0x04C` | OUT1_MIN | RW | s16 | -8192 | Lower output bound; valid DAC configuration requires -8192 <= min < max <= 8191. |
| `0x050` | OUT1_MAX | RW | s16 | 8191 | Upper output bound; valid DAC configuration requires -8192 <= min < max <= 8191. |
| `0x054` | MAX_CORRECTION | RW | u16 | 4096 | Correction magnitude limit; zero disables this limit. Signed16 saturation remains active. |
| `0x058` | INTEGRAL_LIMIT | RW | u32 | 4096 | Integral magnitude limit; zero disables this limit. |
| `0x05C` | CORRECTION_SIGN | RW | u1 | 0 | Bit 0: 0 = +(P+I), 1 = -(P+I). |
| `0x060` | PROCESSING_LATENCY | RO | u32 | 0 | Latest PI internal processing latency in 125 MHz cycles; excludes analog path. |
| `0x064` | HOLD_CONFIG | RW | u4 | 0xc | External HOLD enable, polarity, LPF freeze and resume tracking. |
| `0x068` | LPF_ALPHA | RW | u32 | 5519643 | Unsigned coefficient with 31 fractional bits; 0x80000000 represents 1.0. |
| `0x06C` | FILTERED_ADC | RO | s32 | 0 | Rounded integer output of the Q16.16 low-pass state. |
| `0x080` | WAVEFORM_CONTROL | W1P | u2 | 0 | Write-one ARM/ABORT pulses; reads zero. ABORT takes priority. |
| `0x084` | WAVEFORM_STATUS | RO | u13 | Dynamic | Capture status in bits 8 through 12; other bits read zero. |
| `0x088` | WAVEFORM_LENGTH | RW | u15 | 4096 | Capture length; valid range 1..16384 samples. Configuration is not latched at ARM. |
| `0x08C` | WAVEFORM_PRETRIGGER | RW | u15 | 512 | Pretrigger samples; valid range 0..length-1. Configuration is not latched at ARM. |
| `0x090` | WAVEFORM_TRIGGER_TIMESTAMP_LO | RO | u32 | 0 | Capture trigger timestamp, bits 31:0. |
| `0x094` | WAVEFORM_TRIGGER_TIMESTAMP_HI | RO | u32 | 0 | Capture trigger timestamp, bits 63:32. |
| `0x098` | WAVEFORM_TRIGGER_INDEX | RO | u15 | 0 | Trigger sample index in the exported logical buffer. |
| `0x09C` | WAVEFORM_CAPTURE_ID | RO | u32 | 0 | Completed capture count, modulo 2^32; not cleared by ABORT. |
| `0x0A0` | WAVEFORM_VALID_SAMPLES | RO | u15 | 0 | Number of valid samples after completion; cleared by ABORT. |
| `0x0A4` | WAVEFORM_READ_INDEX | RW | u14 | 0 | Logical sample index for capture RAM readout. |
| `0x0A8` | WAVEFORM_READ_DATA | RO | u18 | Dynamic | Synchronous RAM sample and marker; readout has clocked latency. |

## Bit fields

| Register | Bits | Field | Definition |
|---|---|---|---|
| CONTROL | 0 | AVERAGING_ENABLE | 1 enables block averaging. |
| CONTROL | 1 | FEEDBACK_ENABLE | 1 requests feedback; valid averaging and DAC configuration are also required. |
| CONTROL | 2 | MANUAL_HOLD | 1 requests HOLD. |
| COMMAND | 0 | CLEAR_STATE | Clears PI state, partial averaging block, LPF state and sticky flags; PI/LPF clear is subject to HOLD priority. |
| COMMAND | 1 | CLEAR_UPDATE_COUNT | Clears raw block-mean event count. |
| STATUS | 0 | AVERAGING_ENABLED | Averaging enable. |
| STATUS | 1 | MEAN_VALID_SEEN | Sticky raw mean event. |
| STATUS | 2 | FEEDBACK_ENABLED | Software feedback enable request. |
| STATUS | 3 | CONFIG_VALID | Averaging configuration valid AND DAC configuration valid. |
| STATUS | 4 | OUTPUT_CLAMPED_SEEN | Sticky DAC output clamp event. |
| STATUS | 5 | INTEGRAL_CLAMPED_SEEN | Sticky integral clamp event. |
| STATUS | 6 | CORRECTION_CLAMPED_SEEN | Sticky correction clamp event. |
| STATUS | 7 | PI_UPDATE_SEEN | Sticky PI commit event. |
| STATUS | 8 | WAVEFORM_DONE | Capture complete. |
| STATUS | 9 | WAVEFORM_ERROR | Capture error. |
| STATUS | 10 | WAVEFORM_ARMED | Capture armed. |
| STATUS | 11 | WAVEFORM_TRIGGERED | Capture triggered. |
| STATUS | 12 | WAVEFORM_CONFIG_VALID | Capture configuration valid. |
| STATUS | 13 | MANUAL_HOLD | 1 requests HOLD. |
| STATUS | 14 | HOLD_ACTIVE | Effective HOLD state. |
| STATUS | 15 | TTL_HIGH | Synchronized raw TTL level, before polarity inversion. |
| STATUS | 16 | RESUME_PENDING | First post-HOLD update pending. |
| HOLD_CONFIG | 0 | EXTERNAL_ENABLE | 1 enables external HOLD. |
| HOLD_CONFIG | 1 | ACTIVE_LOW | 0 = active HIGH; 1 = active LOW. |
| HOLD_CONFIG | 2 | FREEZE_LPF | 1 freezes LPF state during HOLD. |
| HOLD_CONFIG | 3 | RESUME_TRACK | 1 enables integral tracking on the first post-HOLD update. |
| WAVEFORM_CONTROL | 0 | ARM | Arms a capture when idle or complete; invalid configuration or busy ARM produces an error. |
| WAVEFORM_CONTROL | 1 | ABORT | Aborts capture and clears DONE, ERROR and valid sample count. |
| WAVEFORM_STATUS | 8 | DONE | Capture complete. |
| WAVEFORM_STATUS | 9 | ERROR | Capture error. |
| WAVEFORM_STATUS | 10 | ARMED | Waiting for trigger. |
| WAVEFORM_STATUS | 11 | TRIGGERED | Capture triggered or complete. |
| WAVEFORM_STATUS | 12 | CONFIG_VALID | 1 <= length <= 16384 and 0 <= pretrigger < length. |
| WAVEFORM_READ_DATA | 15:0 | ADC_SAMPLE_S16 | Signed14 ADC sample sign-extended to signed16. |
| WAVEFORM_READ_DATA | 16 | MEAN_UPDATE_MARKER | Raw block-mean completion marker. |
| WAVEFORM_READ_DATA | 17 | RESERVED | Always zero. |

## Write conditions

- AVG_LENGTH: Writes accepted only when CONTROL[0] = 0.
- OUT1_MIN: Writes accepted only when CONTROL[1] = 0.
- OUT1_MAX: Writes accepted only when CONTROL[1] = 0.
- LPF_ALPHA: Writes accepted only when CONTROL[0] = 0 and 1 <= raw <= 0x80000000.
- WAVEFORM_LENGTH: Hardware accepts writes while busy; changing the live configuration can invalidate capture.
- WAVEFORM_PRETRIGGER: Hardware accepts writes while busy; changing the live configuration can invalidate capture.

## Numeric definitions

- ADC nominal ±1 V range: `V = counts / 8192`; raw signed14 range: `-8192..8191`.
- DAC nominal transfer: `V = offset + counts / 8192`; stock output offset = 0 V; user-modified 0–2 V output offset = 1 V. Actual gain and offset depend on hardware calibration.
- `Kp = KP_Q16 / 2^16` in DAC-count/ADC-count.
- `Ki_per_update = KI_Q31_PER_UPDATE / 2^31`; `Ki_per_second = Ki_per_update * 125000000 / N` for uninterrupted updates, where `N = AVG_LENGTH`.
- `alpha = LPF_ALPHA / 2^31`; `alpha = 1 - exp(-2*pi*fc*N/125000000)`.
- `error = target - filtered_adc`; `P = (error * KP_Q16) >>> 16`. Integral accumulation retains Q31 fractional precision.
- Correction applies the configured sign to P+I, then correction limiting and signed16 saturation. Base addition is followed by configured output bounds and signed14 DAC saturation. Output saturation does not back-calculate the integral.

## Signal and state definitions
- IN1 is the measurement input. OUT1 is the controlled output.
- External HOLD: DIO0_P / FPGA G17, 3.3 V-compatible level. After input synchronization: `hold = manual_hold OR (external_enable AND (ttl_sync XOR active_low))`. Enabled external mode holds while synchronization is not ready.
- HOLD retains the committed output and PI state and cancels pending PI/DAC transactions. HOLD has priority over feedback disable and PI state clear. Raw averaging continues; partial averaging blocks are discarded on HOLD transitions.
- With FREEZE_LPF=1, LPF state is retained during HOLD. With RESUME_TRACK=1, the first resumed update tracks the held output through the integral term and skips that update's Ki increment; configured limits still apply.
- Sticky STATUS flags clear on COMMAND[0] or FPGA reset and can reassert if the source condition remains active.
- UPDATE_COUNT counts raw mean events, not PI commits. Telemetry registers are not an atomic snapshot.
- Capture trigger is the raw mean-completion event after sufficient pretrigger history, not the external HOLD edge. Capture samples are recorded at 125 MS/s.
- Capture configuration is valid when `1 <= length <= 16384` and `0 <= pretrigger < length`. Capture RAM uses synchronous readout; writing READ_INDEX does not immediately produce the corresponding DATA value.
- Capture DATA bits 15:0 contain signed16 ADC data; bit 16 is the mean event marker; bit 17 is zero.