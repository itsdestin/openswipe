# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

cmake_minimum_required(VERSION 3.20)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(swipekb_config_probe LANGUAGES CXX)
endif()
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Widgets)
find_package(KF6Config REQUIRED)
add_executable(swipekb-config config.cpp)
target_link_libraries(swipekb-config PRIVATE Qt6::Core KF6::ConfigCore)
install(TARGETS swipekb-config RUNTIME DESTINATION share/swipe-keyboard/integration)
add_executable(swipekb-settings settings.cpp)
target_link_libraries(swipekb-settings PRIVATE Qt6::Widgets)
install(TARGETS swipekb-settings RUNTIME DESTINATION share/swipe-keyboard/integration)
