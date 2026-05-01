import pytest

from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerEngine, VisualizerType, normalize_hex_color


def test_visualizer_filtergraphs_include_positionable_layer_settings():
    engine = VisualizerEngine()
    for visualizer_type in (VisualizerType.BAR_SPECTRUM, VisualizerType.CIRCULAR_WAVE):
        config = VisualizerConfig(visualizer_type=visualizer_type, x=10, y=20, width=640, height=180, color_hex="#FFCC00", opacity=0.5)
        graph = engine.build_filtergraph(config)
        overlay = engine.overlay_filter(config)
        assert "640x180" in graph
        assert "colorchannelmixer=aa=0.500" in graph
        assert "overlay=10:20" in overlay


def test_particle_flow_uses_streaming_not_spectrum_filtergraph():
    engine = VisualizerEngine()
    config = VisualizerConfig(visualizer_type=VisualizerType.PARTICLE_FLOW)
    with pytest.raises(ValueError, match="streamed RGBA"):
        engine.build_filtergraph(config)
    frame = engine.render_particle_frame(config, [0.5] * 96, frame_index=3)
    assert frame.size == (config.width, config.height)


def test_hex_color_normalization():
    assert normalize_hex_color("0a84ff") == "#0A84FF"
