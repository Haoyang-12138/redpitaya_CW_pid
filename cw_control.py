import mmap
import os
import struct
import time
import math

BASE_ADDRESS = 0x40700000
MAP_SIZE = 0x1000
ADC_CLOCK_HZ = 125000000.0
ADC_VOLTS_PER_COUNT = 1.0 / 8192.0
DAC_COUNTS_PER_VOLT_DELTA = 8192.0
DAC_PROFILE = 'stock'
DAC_PHYSICAL_OFFSET_V = 0.0
MAX_WAVEFORM_SAMPLES = 16384
KNOWN_VERSION = 0x43573241  # "CW2A"

REG_CONTROL = 0x000
REG_COMMAND = 0x004
REG_STATUS = 0x008
REG_VERSION = 0x00C
REG_CAPABILITIES = 0x010
REG_AVG_LENGTH = 0x014
REG_MEAN_ADC_COUNTS = 0x018
REG_UPDATE_COUNT = 0x01C
REG_LAST_UPDATE_TIMESTAMP_LO = 0x020
REG_LAST_UPDATE_TIMESTAMP_HI = 0x024
REG_TARGET = 0x028
REG_ERROR = 0x02C
REG_KP_Q16 = 0x030
REG_KI_Q31_PER_UPDATE = 0x034
REG_P_TERM = 0x038
REG_I_TERM = 0x03C
REG_BASE_OUT1 = 0x040
REG_CORRECTION = 0x044
REG_EFFECTIVE_OUT1 = 0x048
REG_OUT1_MIN = 0x04C
REG_OUT1_MAX = 0x050
REG_MAX_CORRECTION = 0x054
REG_INTEGRAL_LIMIT = 0x058
REG_CORRECTION_SIGN = 0x05C
REG_PROCESSING_LATENCY = 0x060
REG_HOLD_CONFIG = 0x064
REG_LPF_ALPHA = 0x068
REG_FILTERED_ADC = 0x06C

REG_WAVEFORM_CONTROL = 0x080
REG_WAVEFORM_STATUS = 0x084
REG_WAVEFORM_LENGTH = 0x088
REG_WAVEFORM_PRETRIGGER = 0x08C
REG_WAVEFORM_TRIGGER_TIMESTAMP_LO = 0x090
REG_WAVEFORM_TRIGGER_TIMESTAMP_HI = 0x094
REG_WAVEFORM_TRIGGER_INDEX = 0x098
REG_WAVEFORM_CAPTURE_ID = 0x09C
REG_WAVEFORM_VALID_SAMPLES = 0x0A0
REG_WAVEFORM_READ_INDEX = 0x0A4
REG_WAVEFORM_READ_DATA = 0x0A8

CONTROL_AVERAGING_ENABLE = 1 << 0
CONTROL_FEEDBACK_ENABLE = 1 << 1
CONTROL_HOLD_INTEGRATOR = 1 << 2

COMMAND_CLEAR_STATE = 1 << 0
COMMAND_CLEAR_UPDATE_COUNT = 1 << 1

WAVEFORM_ARM = 1 << 0
WAVEFORM_ABORT = 1 << 1


def signed32(value):
    value = int(value) & 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def signed16(value):
    value = int(value) & 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def signed16_from_u32(value):
    return signed16(value & 0xFFFF)


class RegisterMap(object):
    def __init__(self, base_address=BASE_ADDRESS):
        self.fd = None
        self.memory = None
        try:
            self.fd = os.open('/dev/mem', os.O_RDWR | os.O_SYNC)
            self.memory = mmap.mmap(
                self.fd,
                MAP_SIZE,
                mmap.MAP_SHARED,
                mmap.PROT_READ | mmap.PROT_WRITE,
                offset=int(base_address),
            )
        except Exception:
            self.close()
            raise

    def close(self):
        if self.memory is not None:
            self.memory.close()
            self.memory = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def read_u32(self, offset):
        self.memory.seek(int(offset))
        data = self.memory.read(4)
        if len(data) != 4:
            raise IOError('Short MMIO read at 0x{0:X}'.format(int(offset)))
        return struct.unpack('<I', data)[0]

    def read_s32(self, offset):
        return signed32(self.read_u32(offset))

    def write_u32(self, offset, value):
        self.memory.seek(int(offset))
        self.memory.write(struct.pack('<I', int(value) & 0xFFFFFFFF))

    def write_s32(self, offset, value):
        self.write_u32(offset, value)


class CWControl(object):
    def __init__(self, check_version=True):
        self.regs = RegisterMap()
        if check_version:
            version = self.regs.read_u32(REG_VERSION)
            if version != KNOWN_VERSION:
                self.close()
                raise RuntimeError(
                    'Unexpected FPGA version 0x{0:08X}; expected CW02 v0.2 (OUT1) 0x{1:08X}'.format(
                        version, KNOWN_VERSION
                    )
                )

    def close(self):
        if getattr(self, 'regs', None) is not None:
            self.regs.close()
            self.regs = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    @staticmethod
    def adc_counts_to_volts(counts):
        return float(counts) * ADC_VOLTS_PER_COUNT

    @staticmethod
    def adc_volts_to_counts(volts):
        counts = int(round(float(volts) / ADC_VOLTS_PER_COUNT))
        if counts < -8192 or counts > 8191:
            raise ValueError('ADC target must fit signed 14-bit range')
        return counts

    @staticmethod
    def physical_out1_volts_to_counts(volts):
        # The positive endpoint is one signed14 DAC LSB below full scale.
        v = float(volts)
        if v < DAC_PHYSICAL_OFFSET_V - 1.0 or v > DAC_PHYSICAL_OFFSET_V + 1.0:
            raise ValueError("OUT1 voltage outside selected DAC profile")
        counts = int(round((v - DAC_PHYSICAL_OFFSET_V) * DAC_COUNTS_PER_VOLT_DELTA))
        if counts < -8192:
            counts = -8192
        if counts > 8191:
            counts = 8191
        return counts

    @staticmethod
    def dac_counts_to_physical_out1_volts(counts):
        return DAC_PHYSICAL_OFFSET_V + float(counts) / DAC_COUNTS_PER_VOLT_DELTA

    @staticmethod
    def correction_volts_to_counts(delta_volts):
        magnitude = float(delta_volts)
        if not math.isfinite(magnitude) or magnitude < 0:
            raise ValueError("Limit magnitude must be finite and non-negative")
        counts = int(round(magnitude * DAC_COUNTS_PER_VOLT_DELTA))
        if counts > 32767:
            raise ValueError('Correction magnitude too large')
        return counts

    @staticmethod
    def q16_from_float(value):
        raw = int(round(float(value) * 65536.0))
        if raw < -2147483648 or raw > 2147483647:
            raise ValueError('Kp is outside signed Q16.16 range')
        return raw

    @staticmethod
    def ki_q31_per_update(ki_per_s, avg_length):
        dt_s = float(avg_length) / ADC_CLOCK_HZ
        per_update = float(ki_per_s) * dt_s
        if per_update <= -1.0 or per_update >= 1.0:
            raise ValueError('Ki*dt must satisfy -1 < Ki*dt < 1 for signed Q1.31')
        raw = int(round(per_update * 2147483648.0))
        if raw < -2147483648 or raw > 2147483647:
            raise ValueError('Rounded Ki*dt does not fit signed Q1.31')
        return raw, dt_s

    @staticmethod
    def validate_avg_length(avg_length):
        n = int(avg_length)
        if n != avg_length or n < 16 or n > 16384 or (n & (n - 1)) != 0:
            raise ValueError('AVG_LENGTH must be an integer power of two from 16 to 16384')
        return n

    def get_version(self):
        return self.regs.read_u32(REG_VERSION)

    def get_capabilities(self):
        return self.regs.read_u32(REG_CAPABILITIES)

    def _get_control(self):
        return self.regs.read_u32(REG_CONTROL)

    def _set_control_bit(self, bit, enabled):
        value = self._get_control()
        if enabled:
            value |= bit
        else:
            value &= ~bit
        self.regs.write_u32(REG_CONTROL, value)

    def enable_averaging(self, enabled=True):
        self._set_control_bit(CONTROL_AVERAGING_ENABLE, bool(enabled))

    def enable_feedback(self, enabled=True):
        if enabled:
            status = self.get_status()
            if not status['averaging_enabled']:
                raise RuntimeError('Enable averaging before feedback')
            if not status['config_valid']:
                raise RuntimeError('CW configuration is invalid')
        self._set_control_bit(CONTROL_FEEDBACK_ENABLE, bool(enabled))

    def hold_integrator(self, enabled=True):
        # CW02 bit 2 is now complete manual HOLD.
        self._set_control_bit(CONTROL_HOLD_INTEGRATOR, bool(enabled))

    manual_hold = hold_integrator

    def configure_hold(self, external=False, active_low=False, freeze_lpf=True, resume_track=True):
        value = int(bool(external)) | (int(bool(active_low)) << 1) | (int(bool(freeze_lpf)) << 2) | (int(bool(resume_track)) << 3)
        self.regs.write_u32(REG_HOLD_CONFIG, value)
        if self.regs.read_u32(REG_HOLD_CONFIG) != value:
            raise RuntimeError('HOLD configuration readback mismatch')

    @staticmethod
    def lpf_alpha(cutoff_hz, avg_length):
        n = CWControl.validate_avg_length(avg_length)
        fs = ADC_CLOCK_HZ / n
        fc = float(cutoff_hz)
        if not math.isfinite(fc) or not 0 < fc < fs / 10:
            raise ValueError('LPF cutoff must be positive and below fs/10')
        return max(1, round(-math.expm1(-2 * math.pi * fc / fs) * 2**31))

    def set_lpf(self, cutoff_hz):
        if self.get_status()['averaging_enabled']:
            raise RuntimeError('Disable averaging before setting LPF')
        alpha = self.lpf_alpha(cutoff_hz, self.regs.read_u32(REG_AVG_LENGTH))
        self.regs.write_u32(REG_LPF_ALPHA, alpha)
        if self.regs.read_u32(REG_LPF_ALPHA) != alpha:
            raise RuntimeError('LPF coefficient readback mismatch')
        return alpha

    def clear_state(self, clear_update_count=False):
        if self.get_status()['hold_active']:
            raise RuntimeError('Release HOLD before clearing PI state; HOLD preserves the committed state')
        command = COMMAND_CLEAR_STATE
        if clear_update_count:
            command |= COMMAND_CLEAR_UPDATE_COUNT
        self.regs.write_u32(REG_COMMAND, command)

    def clear_update_count(self):
        self.regs.write_u32(REG_COMMAND, COMMAND_CLEAR_UPDATE_COUNT)

    def configure(self, avg_length, target_adc_v, kp, ki_per_s,
                  base_out1_v, out1_min_v, out1_max_v,
                  max_correction_v, integral_limit_v,
                  correction_sign=-1, lpf_cutoff_hz=50.0):
        if not math.isfinite(float(correction_sign)) or float(correction_sign) not in (-1.0, 1.0):
            raise ValueError("correction_sign must be +1 or -1")
        n = self.validate_avg_length(avg_length)
        target_counts = self.adc_volts_to_counts(target_adc_v)
        kp_q16 = self.q16_from_float(kp)
        ki_q31, dt_s = self.ki_q31_per_update(ki_per_s, n)
        base_counts = self.physical_out1_volts_to_counts(base_out1_v)
        min_counts = self.physical_out1_volts_to_counts(out1_min_v)
        max_counts = self.physical_out1_volts_to_counts(out1_max_v)
        if min_counts >= max_counts:
            raise ValueError('OUT1 minimum must be below maximum')
        if base_counts < min_counts or base_counts > max_counts:
            raise ValueError('BASE_OUT1 must lie inside OUT1 min/max')
        max_corr_counts = self.correction_volts_to_counts(max_correction_v)
        int_limit_counts = self.correction_volts_to_counts(integral_limit_v)

        if self.get_status()['hold_active']:
            raise RuntimeError('Release HOLD before reconfiguring (disconnect actuator first)')
        self.lpf_alpha(lpf_cutoff_hz, n)
        # Configuration changes are deliberately made with the real-time loop off.
        self.enable_feedback(False)
        self.enable_averaging(False)

        self.regs.write_u32(REG_AVG_LENGTH, n)
        alpha = self.set_lpf(lpf_cutoff_hz)
        self.regs.write_s32(REG_TARGET, target_counts)
        self.regs.write_s32(REG_KP_Q16, kp_q16)
        self.regs.write_s32(REG_KI_Q31_PER_UPDATE, ki_q31)
        self.regs.write_u32(REG_BASE_OUT1, base_counts & 0xFFFF)
        self.regs.write_u32(REG_OUT1_MIN, min_counts & 0xFFFF)
        self.regs.write_u32(REG_OUT1_MAX, max_counts & 0xFFFF)
        self.regs.write_u32(REG_MAX_CORRECTION, max_corr_counts)
        self.regs.write_u32(REG_INTEGRAL_LIMIT, int_limit_counts)
        self.regs.write_u32(REG_CORRECTION_SIGN, 1 if float(correction_sign) < 0 else 0)

        # Read back all configuration before starting the averaging pipeline.
        expected = {
            REG_AVG_LENGTH: n, REG_LPF_ALPHA: alpha, REG_TARGET: target_counts,
            REG_KP_Q16: kp_q16, REG_KI_Q31_PER_UPDATE: ki_q31,
            REG_MAX_CORRECTION: max_corr_counts, REG_INTEGRAL_LIMIT: int_limit_counts,
            REG_CORRECTION_SIGN: 1 if float(correction_sign) < 0 else 0,
        }
        for address, value in expected.items():
            if self.regs.read_u32(address) != (value & 0xFFFFFFFF):
                raise RuntimeError('Configuration readback mismatch at 0x{0:03X}'.format(address))
        for address, value in ((REG_BASE_OUT1, base_counts), (REG_OUT1_MIN, min_counts),
                               (REG_OUT1_MAX, max_counts)):
            if signed16_from_u32(self.regs.read_u32(address)) != value:
                raise RuntimeError('Configuration readback mismatch at 0x{0:03X}'.format(address))

        self.clear_state(clear_update_count=True)
        self.enable_averaging(True)

        return {
            'avg_length': n,
            'lpf_cutoff_hz': lpf_cutoff_hz,
            'lpf_alpha': alpha,
            'averaging_time_s': dt_s,
            'update_rate_hz': 1.0 / dt_s,
            'target_counts': target_counts,
            'target_adc_v': float(target_adc_v),
            'kp': float(kp),
            'kp_q16': kp_q16,
            'ki_per_s': float(ki_per_s),
            'ki_q31_per_update': ki_q31,
            'base_out1_counts': base_counts,
            'base_out1_v': float(base_out1_v),
            'out1_min_counts': min_counts,
            'out1_max_counts': max_counts,
            'max_correction_counts': max_corr_counts,
            'integral_limit_counts': int_limit_counts,
            'correction_sign': -1 if float(correction_sign) < 0 else 1,
        }

    def set_base_out1_v(self, physical_voltage_v):
        """Set the open-loop/base physical OUT1 level while feedback is OFF."""
        if self.get_status()['feedback_enabled']:
            raise RuntimeError('CW feedback must be OFF before changing BASE_OUT1')
        if self.get_status()["hold_active"]:
            raise RuntimeError("Release HOLD before changing BASE_OUT1")
        counts = self.physical_out1_volts_to_counts(physical_voltage_v)
        min_counts = signed16_from_u32(self.regs.read_u32(REG_OUT1_MIN))
        max_counts = signed16_from_u32(self.regs.read_u32(REG_OUT1_MAX))
        if counts < min_counts or counts > max_counts:
            raise ValueError('BASE_OUT1 must lie inside configured OUT1 min/max')
        self.regs.write_u32(REG_BASE_OUT1, counts & 0xFFFF)
        if signed16_from_u32(self.regs.read_u32(REG_BASE_OUT1)) != counts:
            raise RuntimeError("BASE_OUT1 readback mismatch")
        return {
            'base_out1_counts': counts,
            'base_out1_v': self.dac_counts_to_physical_out1_volts(counts),
        }

    def set_out1_limits_v(self, minimum_v, maximum_v):
        """Set physical OUT1 clamp limits while feedback is OFF."""
        if self.get_status()['feedback_enabled']:
            raise RuntimeError('CW feedback must be OFF before changing OUT1 limits')
        if self.get_status()["hold_active"]:
            raise RuntimeError("Release HOLD before changing OUT1 limits")
        minimum_counts = self.physical_out1_volts_to_counts(minimum_v)
        maximum_counts = self.physical_out1_volts_to_counts(maximum_v)
        if minimum_counts >= maximum_counts:
            raise ValueError('OUT1 minimum must be below maximum')
        base = signed16_from_u32(self.regs.read_u32(REG_BASE_OUT1))
        if not minimum_counts <= base <= maximum_counts:
            raise ValueError("Existing BASE_OUT1 must lie inside new limits")
        self.regs.write_u32(REG_OUT1_MIN, minimum_counts & 0xFFFF)
        self.regs.write_u32(REG_OUT1_MAX, maximum_counts & 0xFFFF)
        for address, value in ((REG_OUT1_MIN, minimum_counts), (REG_OUT1_MAX, maximum_counts)):
            if signed16_from_u32(self.regs.read_u32(address)) != value:
                raise RuntimeError("OUT1 limit readback mismatch")
        return {
            'minimum_counts': minimum_counts,
            'maximum_counts': maximum_counts,
            'minimum_v': float(minimum_v),
            'maximum_v': float(maximum_v),
        }

    def set_target_adc_v(self, target_adc_v):
        counts = self.adc_volts_to_counts(target_adc_v)
        self.regs.write_s32(REG_TARGET, counts)
        return counts

    def get_status(self):
        raw = self.regs.read_u32(REG_STATUS)
        return {
            'raw': raw,
            'averaging_enabled': bool(raw & (1 << 0)),
            'mean_valid_seen': bool(raw & (1 << 1)),
            'feedback_enabled': bool(raw & (1 << 2)),
            'config_valid': bool(raw & (1 << 3)),
            'output_clamped_seen': bool(raw & (1 << 4)),
            'integral_clamped_seen': bool(raw & (1 << 5)),
            'correction_clamped_seen': bool(raw & (1 << 6)),
            'pi_update_seen': bool(raw & (1 << 7)),
            'waveform_done': bool(raw & (1 << 8)),
            'waveform_error': bool(raw & (1 << 9)),
            'waveform_armed': bool(raw & (1 << 10)),
            'waveform_triggered': bool(raw & (1 << 11)),
            'waveform_config_valid': bool(raw & (1 << 12)),
            'hold_integrator': bool(raw & (1 << 13)),
            'hold_active': bool(raw & (1 << 14)),
            'ttl_high': bool(raw & (1 << 15)),
            'resume_pending': bool(raw & (1 << 16)),
        }

    def read_live(self):
        mean_counts = self.regs.read_s32(REG_MEAN_ADC_COUNTS)
        target_counts = self.regs.read_s32(REG_TARGET)
        error_counts = self.regs.read_s32(REG_ERROR)
        p_counts = self.regs.read_s32(REG_P_TERM)
        i_counts = self.regs.read_s32(REG_I_TERM)
        corr_counts = signed16_from_u32(self.regs.read_u32(REG_CORRECTION))
        base_counts = signed16_from_u32(self.regs.read_u32(REG_BASE_OUT1))
        effective_counts = signed16_from_u32(self.regs.read_u32(REG_EFFECTIVE_OUT1))
        min_counts = signed16_from_u32(self.regs.read_u32(REG_OUT1_MIN))
        max_counts = signed16_from_u32(self.regs.read_u32(REG_OUT1_MAX))
        ts = self._read_timestamp(REG_LAST_UPDATE_TIMESTAMP_LO, REG_LAST_UPDATE_TIMESTAMP_HI)
        avg_length = self.regs.read_u32(REG_AVG_LENGTH) & 0x7FFF
        return {
            'mean_adc_counts': mean_counts,
            'filtered_adc_v': self.adc_counts_to_volts(self.regs.read_s32(REG_FILTERED_ADC)),
            'hold_config': self.regs.read_u32(REG_HOLD_CONFIG),
            'lpf_alpha': self.regs.read_u32(REG_LPF_ALPHA),
            'mean_adc_v': self.adc_counts_to_volts(mean_counts),
            'update_count': self.regs.read_u32(REG_UPDATE_COUNT),
            'last_update_timestamp_cycles': ts,
            'last_update_timestamp_s': float(ts) / ADC_CLOCK_HZ,
            'avg_length': avg_length,
            'averaging_time_s': float(avg_length) / ADC_CLOCK_HZ if avg_length else 0.0,
            'update_rate_hz': ADC_CLOCK_HZ / float(avg_length) if avg_length else 0.0,
            'target_counts': target_counts,
            'target_adc_v': self.adc_counts_to_volts(target_counts),
            'error_counts': error_counts,
            'error_v': self.adc_counts_to_volts(error_counts),
            'p_term_counts': p_counts,
            'i_term_counts': i_counts,
            'correction_counts': corr_counts,
            'correction_delta_v': float(corr_counts) / DAC_COUNTS_PER_VOLT_DELTA,
            'base_out1_counts': base_counts,
            'base_out1_v': self.dac_counts_to_physical_out1_volts(base_counts),
            'effective_out1_counts': effective_counts,
            'effective_out1_v': self.dac_counts_to_physical_out1_volts(effective_counts),
            'out1_min_counts': min_counts,
            'out1_max_counts': max_counts,
            'processing_latency_cycles': self.regs.read_u32(REG_PROCESSING_LATENCY),
        }

    def configure_waveform_capture(self, length_samples=4096, pretrigger_samples=512):
        state = self.get_waveform_status()
        if state['armed'] or (state['triggered'] and not state['capture_done']):
            raise RuntimeError('Abort the active waveform capture before changing its configuration')
        if int(length_samples) != length_samples or int(pretrigger_samples) != pretrigger_samples:
            raise ValueError("Capture length and pretrigger must be integers")
        length_samples = int(length_samples)
        pretrigger_samples = int(pretrigger_samples)
        if length_samples < 1 or length_samples > MAX_WAVEFORM_SAMPLES:
            raise ValueError('waveform length must be 1..16384')
        if pretrigger_samples < 0 or pretrigger_samples >= length_samples:
            raise ValueError('pretrigger must satisfy 0 <= pretrigger < length')
        self.regs.write_u32(REG_WAVEFORM_LENGTH, length_samples)
        self.regs.write_u32(REG_WAVEFORM_PRETRIGGER, pretrigger_samples)
        if (self.regs.read_u32(REG_WAVEFORM_LENGTH) != length_samples or
                self.regs.read_u32(REG_WAVEFORM_PRETRIGGER) != pretrigger_samples):
            raise RuntimeError("Capture configuration readback mismatch")

    def arm_waveform_capture(self):
        status = self.get_status()
        if not status['config_valid']:
            raise RuntimeError('Invalid CW configuration')
        if not status['averaging_enabled']:
            raise RuntimeError('Waveform trigger is the next CW mean update; averaging must be enabled')
        self.regs.write_u32(REG_WAVEFORM_CONTROL, WAVEFORM_ARM)

    def abort_waveform_capture(self):
        self.regs.write_u32(REG_WAVEFORM_CONTROL, WAVEFORM_ABORT)

    def get_waveform_status(self):
        raw = self.regs.read_u32(REG_WAVEFORM_STATUS)
        ts = self._read_timestamp(REG_WAVEFORM_TRIGGER_TIMESTAMP_LO, REG_WAVEFORM_TRIGGER_TIMESTAMP_HI)
        return {
            'raw': raw,
            'capture_done': bool((raw >> 8) & 1),
            'capture_error': bool((raw >> 9) & 1),
            'armed': bool((raw >> 10) & 1),
            'triggered': bool((raw >> 11) & 1),
            'config_valid': bool((raw >> 12) & 1),
            'length_samples': self.regs.read_u32(REG_WAVEFORM_LENGTH) & 0x7FFF,
            'pretrigger_samples': self.regs.read_u32(REG_WAVEFORM_PRETRIGGER) & 0x7FFF,
            'trigger_timestamp_cycles': ts,
            'trigger_timestamp_s': float(ts) / ADC_CLOCK_HZ,
            'trigger_index': self.regs.read_u32(REG_WAVEFORM_TRIGGER_INDEX) & 0x7FFF,
            'capture_id': self.regs.read_u32(REG_WAVEFORM_CAPTURE_ID),
            'valid_sample_count': self.regs.read_u32(REG_WAVEFORM_VALID_SAMPLES) & 0x7FFF,
        }

    def read_waveform_sample(self, index):
        if int(index) != index:
            raise ValueError("waveform index must be an integer")
        index = int(index)
        if index < 0 or index >= MAX_WAVEFORM_SAMPLES:
            raise ValueError('waveform index out of range')
        self.regs.write_u32(REG_WAVEFORM_READ_INDEX, index)
        # Extra bus round trips allow the registered RAM read path to advance.
        if self.regs.read_u32(REG_WAVEFORM_READ_INDEX) != index:
            raise RuntimeError("Waveform read-index mismatch")
        self.regs.read_u32(REG_WAVEFORM_READ_DATA)
        word = self.regs.read_u32(REG_WAVEFORM_READ_DATA) & 0x3FFFF
        adc16 = signed16(word & 0xFFFF)
        return {
            'index': index,
            'word': word,
            'adc_counts': adc16,
            'adc_v': self.adc_counts_to_volts(adc16),
            'cw_mean_update_marker': bool((word >> 16) & 1),
        }

    def read_waveform(self):
        status = self.get_waveform_status()
        if not status['capture_done']:
            raise RuntimeError('No completed waveform is available')
        n = int(status['valid_sample_count'])
        if status["capture_error"] or not 1 <= n <= MAX_WAVEFORM_SAMPLES or n != status["length_samples"]:
            raise RuntimeError("Invalid completed capture metadata")
        samples = [self.read_waveform_sample(i) for i in range(n)]
        final = self.get_waveform_status()
        if not final["capture_done"] or final["capture_error"] or final["capture_id"] != status["capture_id"]:
            raise RuntimeError("Capture changed during readout")
        return samples

    def acquire_waveform(self, length_samples=4096, pretrigger_samples=512, timeout_s=1.0):
        timeout_s = float(timeout_s)
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("Capture timeout must be finite and positive")
        self.abort_waveform_capture()
        self.configure_waveform_capture(length_samples, pretrigger_samples)
        self.arm_waveform_capture()
        deadline = time.monotonic() + float(timeout_s)
        while time.monotonic() < deadline:
            status = self.get_waveform_status()
            if status['capture_error']:
                raise RuntimeError('FPGA waveform capture error')
            if status['capture_done']:
                samples = self.read_waveform()
                return status, samples
            time.sleep(0.001)
        self.abort_waveform_capture()
        raise RuntimeError('Timed out waiting for waveform capture')

    def _read_timestamp(self, low_offset, high_offset):
        # The live timestamp changes every mean update. Retry if its high word
        # rolls over during the two MMIO reads (~34.4 s at 125 MHz).
        for _ in range(8):
            high = self.regs.read_u32(high_offset)
            low = self.regs.read_u32(low_offset)
            if high == self.regs.read_u32(high_offset):
                return (high << 32) | low
        raise RuntimeError('Timestamp changed repeatedly during MMIO read')
