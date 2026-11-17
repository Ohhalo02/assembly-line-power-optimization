"""Deliberately small fake solvers for testing runner failure modes."""
import os
import time


def good(instance, *, timeout_sec, seed, threads, report_incumbent):
    return dict(status="OPTIMAL", stop_reason="test_fixture", objective=7,
                solution=dict(station={1: 1}, start_time={1: 0}),
                metadata=dict(seed_received=seed, threads_received=threads))


def invalid(instance, **kwargs):
    return dict(status="OPTIMAL", objective=1, solution=dict(station={1: 99}, start_time={1: 0}))


def crash(instance, **kwargs):
    os._exit(4)


def hang(instance, **kwargs):
    time.sleep(60)


def incumbent_then_hang(instance, *, report_incumbent, **kwargs):
    report_incumbent(dict(status="FEASIBLE", objective=7, solution=dict(station={1: 1}, start_time={1: 0})))
    time.sleep(60)
