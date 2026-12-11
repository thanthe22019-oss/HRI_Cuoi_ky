"""Publish named semantic regions as RViz markers without controlling motion."""

import argparse
import math
from pathlib import Path
import unicodedata

from geometry_msgs.msg import Point
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from tb4_voice_control.map_model import load_occupancy_map, pixel_to_ros
from tb4_voice_control.regions import load_regions
from visualization_msgs.msg import Marker, MarkerArray


def rviz_label(name):
    """Use ASCII transliteration for RViz's limited text marker renderer."""
    decomposed = unicodedata.normalize('NFKD', name.replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c if ord(c) < 128 else '?' for c in decomposed
                   if not unicodedata.combining(c))


def build_markers(semantic_map, occupancy):
    """Build a boundary, label, and goal arrow for every named region."""
    result = MarkerArray()
    height = occupancy.image.shape[0]
    for region in semantic_map.regions:
        boundary, label, arrow = Marker(), Marker(), Marker()
        for marker, kind in ((boundary, Marker.LINE_STRIP),
                             (label, Marker.TEXT_VIEW_FACING), (arrow, Marker.ARROW)):
            marker.header.frame_id = semantic_map.frame_id
            marker.ns = region.id
            marker.type = kind
            marker.action = Marker.ADD
            marker.pose.orientation.w = 1.0
            marker.color.r, marker.color.g, marker.color.b = (
                channel / 255.0 for channel in region.color)
            marker.color.a = 1.0
        boundary.id, label.id, arrow.id = 0, 1, 2
        boundary.scale.x = 0.06
        for pixel in (*region.polygon_pixels, region.polygon_pixels[0]):
            x, y = pixel_to_ros(pixel, occupancy.metadata, height)
            point = Point()
            point.x, point.y, point.z = x, y, 0.08
            boundary.points.append(point)
        label.text = rviz_label(region.name)
        label.scale.z = 0.4
        label.pose.position.x, label.pose.position.y = region.goal.x, region.goal.y
        label.pose.position.z = 0.6
        arrow.scale.x, arrow.scale.y, arrow.scale.z = 0.55, 0.14, 0.14
        arrow.pose.position.x, arrow.pose.position.y = region.goal.x, region.goal.y
        arrow.pose.position.z = 0.16
        arrow.pose.orientation.z = math.sin(region.goal.yaw / 2.0)
        arrow.pose.orientation.w = math.cos(region.goal.yaw / 2.0)
        result.markers.extend((boundary, label, arrow))
    return result


class RegionMarkerNode(Node):
    """Publish markers periodically and retain them for late subscribers."""

    def __init__(self, markers):
        super().__init__('region_markers')
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                         durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.publisher = self.create_publisher(MarkerArray, 'semantic_regions', qos)
        self.markers = markers
        self.publisher.publish(self.markers)
        self.timer = self.create_timer(1.0, self.publish_markers)
        self.get_logger().info('Publishing regions on semantic_regions')

    def publish_markers(self):
        """Refresh markers for subscribers that do not request retained data."""
        self.publisher.publish(self.markers)


def main(args=None):
    """Load a regions YAML and publish its geometry until stopped."""
    parser = argparse.ArgumentParser(description='Publish semantic regions for RViz')
    parser.add_argument('--regions', type=Path, required=True)
    options, ros_args = parser.parse_known_args(args)
    semantic = load_regions(options.regions)
    occupancy = load_occupancy_map(semantic.map_yaml)
    markers = build_markers(semantic, occupancy)
    rclpy.init(args=ros_args)
    node = RegionMarkerNode(markers)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
