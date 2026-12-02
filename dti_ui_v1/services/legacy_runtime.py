"""Public API compatibility for the v6.0.6 research interface."""

from urllib.parse import urlparse

PUBLIC_CLASS_ENDPOINT = "https://dti-class-api.onrender.com/class/compute"


def vanilla_request(endpoint, payload):
    """Keep the legacy probe contract while adapting the public compute route."""
    request = dict(payload)
    if urlparse(endpoint).path.rstrip("/") == "/class/compute":
        request["ln10_10_As"] = request.pop("ln1010A_s")
        request["f_EDE"] = 0.0
    return request


def vanilla_response(endpoint, body):
    """Expose public CLASS derived quantities under the existing probe names."""
    if urlparse(endpoint).path.rstrip("/") != "/class/compute":
        return body
    result = dict(body)
    derived = body.get("derived", {})
    result["ok"] = body.get("status") == "ok"
    result["endpoint"] = endpoint
    result["derived_parameters"] = {
        target: derived[source]
        for source, target in {
            "h": "h",
            "Omega_m_computed": "Omega0_m",
            "age_Gyr_CLASS": "age",
            "rs_drag_Mpc_CLASS": "rs_drag",
            "sigma8_CLASS": "sigma8",
            "S8_CLASS": "S8",
        }.items()
        if source in derived
    }
    return result
