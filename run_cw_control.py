#!/usr/bin/env python3
from __future__ import print_function
import argparse
import csv
import math
import time

from cw_control import CWControl, ADC_CLOCK_HZ, DAC_PHYSICAL_OFFSET_V, DAC_PROFILE

# ---------------------------------------------------------------------------
# Parameter configuration.
# ---------------------------------------------------------------------------
AVG_LENGTH = 1024
TARGET_ADC_V = 0.250
KP = 0.0
KI_PER_S = 0.0

# OUT1 physical voltage convention, selected by DAC profile.
BASE_OUT1_V = DAC_PHYSICAL_OFFSET_V
OUT1_MIN_V = DAC_PHYSICAL_OFFSET_V - 0.1
OUT1_MAX_V = DAC_PHYSICAL_OFFSET_V + 0.1
MAX_CORRECTION_V = 0.100
INTEGRAL_LIMIT_V = 0.100

# +1 means a positive PI result increases DAC code/physical OUT1 voltage.
# -1 means a positive PI result decreases OUT1.  Choose from plant polarity.
CORRECTION_SIGN = 1
LPF_CUTOFF_HZ = 50.0

WAVEFORM_LENGTH = 4096
WAVEFORM_PRETRIGGER = 512


def print_status(c):
    status = c.get_status()
    live = c.read_live()
    w = c.get_waveform_status()
    print('CW02 status; DAC profile:', DAC_PROFILE)
    print('HOLD active / TTL high / resume pending:', status['hold_active'], status['ttl_high'], status['resume_pending'])
    print('Filtered ADC (V):', live['filtered_adc_v'])
    print('HOLD config / LPF alpha:', hex(live['hold_config']), live['lpf_alpha'])
    print('-----------')
    print('version:                       0x{0:08X}'.format(c.get_version()))
    print('capabilities:                  0x{0:08X}'.format(c.get_capabilities()))
    print('averaging enabled/config:      {0}/{1}'.format(
        1 if status['averaging_enabled'] else 0,
        1 if status['config_valid'] else 0))
    print('feedback enabled:              {0}'.format(1 if status['feedback_enabled'] else 0))
    print('manual HOLD:                   {0}'.format(1 if status['hold_integrator'] else 0))
    print('mean valid seen:               {0}'.format(1 if status['mean_valid_seen'] else 0))
    print('AVG length/time/update rate:   {0} / {1:.3f} us / {2:.3f} Hz'.format(
        live['avg_length'], live['averaging_time_s'] * 1e6, live['update_rate_hz']))
    print('CW mean ADC1:                  {0} counts ({1:.6f} V)'.format(
        live['mean_adc_counts'], live['mean_adc_v']))
    print('CW update count:               {0}'.format(live['update_count']))
    print('CW target:                     {0} counts ({1:.6f} V)'.format(
        live['target_counts'], live['target_adc_v']))
    print('CW error:                      {0} counts ({1:.6f} V)'.format(
        live['error_counts'], live['error_v']))
    print('CW P / I:                      {0} / {1} DAC counts'.format(
        live['p_term_counts'], live['i_term_counts']))
    print('CW correction:                 {0} counts ({1:+.6f} V delta)'.format(
        live['correction_counts'], live['correction_delta_v']))
    print('CW base OUT1:                  {0} counts ({1:.6f} V physical)'.format(
        live['base_out1_counts'], live['base_out1_v']))
    print('CW effective OUT1:             {0} counts ({1:.6f} V physical)'.format(
        live['effective_out1_counts'], live['effective_out1_v']))
    print('CW OUT1 clamp min/max:         {0} / {1} counts'.format(
        live['out1_min_counts'], live['out1_max_counts']))
    print('PI processing latency:         {0} cycles'.format(live['processing_latency_cycles']))
    print('clamp seen output/int/corr:    {0}/{1}/{2}'.format(
        1 if status['output_clamped_seen'] else 0,
        1 if status['integral_clamped_seen'] else 0,
        1 if status['correction_clamped_seen'] else 0))
    print('waveform armed/trig/done/error:{0}/{1}/{2}/{3}'.format(
        1 if w['armed'] else 0,
        1 if w['triggered'] else 0,
        1 if w['capture_done'] else 0,
        1 if w['capture_error'] else 0))
    print('waveform id/valid/trigger:     {0}/{1}/{2}'.format(
        w['capture_id'], w['valid_sample_count'], w['trigger_index']))


def apply_config(c):
    info = c.configure(
        avg_length=AVG_LENGTH,
        target_adc_v=TARGET_ADC_V,
        kp=KP,
        ki_per_s=KI_PER_S,
        base_out1_v=BASE_OUT1_V,
        out1_min_v=OUT1_MIN_V,
        out1_max_v=OUT1_MAX_V,
        max_correction_v=MAX_CORRECTION_V,
        integral_limit_v=INTEGRAL_LIMIT_V,
        correction_sign=CORRECTION_SIGN,
        lpf_cutoff_hz=LPF_CUTOFF_HZ,
    )
    print('CW configuration:', info)
    print_status(c)


def write_waveform_csv(path, status, samples):
    trigger_index = int(status['trigger_index'])
    with open(path, 'w') as handle:
        writer = csv.writer(handle)
        writer.writerow([
            'sample_index',
            'time_relative_trigger_s',
            'adc_counts',
            'adc_v',
            'cw_mean_update_marker',
        ])
        for sample in samples:
            index = int(sample['index'])
            writer.writerow([
                index,
                (index - trigger_index) / ADC_CLOCK_HZ,
                sample['adc_counts'],
                sample['adc_v'],
                1 if sample['cw_mean_update_marker'] else 0,
            ])


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command')

    sub.add_parser('apply')
    sub.add_parser('show')
    sub.add_parser('averaging-on')
    sub.add_parser('averaging-off')
    sub.add_parser('feedback-on')
    sub.add_parser('feedback-off')
    sub.add_parser('clear-state')
    sub.add_parser('hold-on')
    sub.add_parser('hold-off')
    h = sub.add_parser('hold-config')
    h.add_argument('--external', action='store_true')
    h.add_argument('--active-low', action='store_true')
    h.add_argument('--keep-lpf-running', action='store_true')
    h.add_argument('--no-resume-track', action='store_true')
    p_base = sub.add_parser('set-base-v')
    p_base.add_argument('volts', type=float)
    sub.add_parser('waveform-status')
    sub.add_parser('waveform-abort')

    p_target = sub.add_parser('set-target-v')
    p_target.add_argument('volts', type=float)

    p_monitor = sub.add_parser('monitor')
    p_monitor.add_argument('--interval', type=float, default=0.1)
    p_monitor.add_argument('--count', type=int, default=100)

    p_wave = sub.add_parser('waveform-capture')
    p_wave.add_argument('--length-samples', type=int, default=WAVEFORM_LENGTH)
    p_wave.add_argument('--pretrigger-samples', type=int, default=WAVEFORM_PRETRIGGER)
    p_wave.add_argument('--timeout-s', type=float, default=1.0)
    p_wave.add_argument('--csv', default='cw_waveform.csv')

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 2

    if args.command == 'monitor' and (not math.isfinite(args.interval) or args.interval < 0 or args.count < 1):
        parser.error('monitor requires a finite non-negative interval and count >= 1')
    if args.command == 'waveform-capture':
        if not 1 <= args.length_samples <= 16384 or not 0 <= args.pretrigger_samples < args.length_samples:
            parser.error('invalid waveform length/pretrigger')
        if not math.isfinite(args.timeout_s) or args.timeout_s <= 0:
            parser.error('timeout must be finite and positive')

    with CWControl() as c:
        if args.command == 'apply':
            apply_config(c)
        elif args.command == 'show':
            print_status(c)
        elif args.command == 'averaging-on':
            c.enable_averaging(True)
        elif args.command == 'averaging-off':
            c.enable_feedback(False)
            c.enable_averaging(False)
        elif args.command == 'feedback-on':
            c.enable_feedback(True)
        elif args.command == 'feedback-off':
            c.enable_feedback(False)
        elif args.command == 'hold-on':
            c.manual_hold(True)
        elif args.command == 'hold-off':
            c.manual_hold(False)
        elif args.command == 'hold-config':
            c.configure_hold(args.external, args.active_low, not args.keep_lpf_running, not args.no_resume_track)
        elif args.command == 'clear-state':
            c.clear_state(clear_update_count=True)
        elif args.command == 'set-base-v':
            print(c.set_base_out1_v(args.volts))
        elif args.command == 'set-target-v':
            counts = c.set_target_adc_v(args.volts)
            print('CW target: {0} V -> {1} counts'.format(args.volts, counts))
        elif args.command == 'waveform-status':
            print(c.get_waveform_status())
        elif args.command == 'waveform-abort':
            c.abort_waveform_capture()
        elif args.command == 'waveform-capture':
            status, samples = c.acquire_waveform(
                length_samples=args.length_samples,
                pretrigger_samples=args.pretrigger_samples,
                timeout_s=args.timeout_s,
            )
            write_waveform_csv(args.csv, status, samples)
            print('Waveform complete: id={0}, samples={1}, trigger_index={2}, trigger_time={3:.9g}s -> {4}'.format(
                status['capture_id'], status['valid_sample_count'],
                status['trigger_index'], status['trigger_timestamp_s'], args.csv))
        elif args.command == 'monitor':
            print('time_s mean_counts mean_v target_v error_counts error_v P I correction effective_out1_v updates')
            for _ in range(int(args.count)):
                live = c.read_live()
                print('{0:.6f} {1:d} {2:.9g} {3:.9g} {4:d} {5:.9g} {6:d} {7:d} {8:d} {9:.9g} {10:d}'.format(
                    time.time(), live['mean_adc_counts'], live['mean_adc_v'],
                    live['target_adc_v'], live['error_counts'], live['error_v'],
                    live['p_term_counts'], live['i_term_counts'],
                    live['correction_counts'], live['effective_out1_v'],
                    live['update_count']))
                time.sleep(float(args.interval))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
