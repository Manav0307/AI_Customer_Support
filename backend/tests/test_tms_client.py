import pytest

from app.tms.client import TmsRejected, TmsUnavailable


def first_awb(world) -> str:
    return world.tms.ndrs[0]["awb"]


@pytest.mark.parametrize("kind", ["error", "hang", "rate_limit"])
async def test_reads_survive_every_kind_of_failure(world, kind):
    await world.fault(kind, times=2)
    assert (await world.client.get_shipment(first_awb(world)))["status"] == "NDR"


async def test_gives_up_when_the_tms_stays_down(world):
    await world.fault("error", times=99)
    with pytest.raises(TmsUnavailable):
        await world.client.get_shipment(first_awb(world))
    assert world.app.state.faults[0].times == 95  # exactly 4 tries


async def test_refusals_are_not_retried(world):
    before = world.tms.calls_in_window
    with pytest.raises(TmsRejected) as error:
        await world.client.write(
            first_awb(world),
            "reattempt",
            {"date": "2020-01-01", "slot": "morning"},
            idempotency_key="k",
        )
    assert error.value.code == "BAD_DATE"
    assert world.tms.calls_in_window - before == 1


async def test_notices_a_result_for_another_shipment(world):
    first, second = (n["awb"] for n in world.tms.ndrs[:2])
    await world.client.write(first, "rto", {"reason": "x"}, idempotency_key="same")
    with pytest.raises(TmsRejected) as error:
        await world.client.write(second, "rto", {"reason": "x"}, idempotency_key="same")
    assert error.value.code == "WRONG_SHIPMENT"


@pytest.mark.parametrize("pincode", ["41102", "4110211", "abcdef", "४११०२१", "../ndr"])
async def test_impossible_pincodes_never_reach_the_tms(world, pincode):
    before = world.tms.calls_in_window
    assert (await world.client.check_pincode(pincode))["valid"] is False
    assert world.tms.calls_in_window == before
