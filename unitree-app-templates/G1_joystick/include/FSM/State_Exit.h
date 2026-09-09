// Copyright (c) 2025, Unitree Robotics Co., Ltd.
// All rights reserved.

#pragma once

#include "FSMState.h"
#include "unitree/robot/g1/loco/g1_loco_api.hpp"
#include "unitree/robot/g1/loco/g1_loco_client.hpp"

class State_Exit : public FSMState
{
public:
    State_Exit(int state, std::string state_string = "Exit") 
    : FSMState(state, state_string) 
    {
        auto motor_mode = param::config["FSM"]["Passive"]["mode"];
        if(motor_mode.IsDefined())
        {
            auto values = motor_mode.as<std::vector<int>>();
            for(int i(0); i<values.size(); ++i)
            {
                lowcmd->msg_.motor_cmd()[i].mode() = values[i];
            }
        }

        loco_client_.Init();
    } 

    void enter()
    {
        // set gain
        static auto kd = param::config["FSM"]["Passive"]["kd"].as<std::vector<float>>();
        for(int i(0); i < kd.size(); ++i)
        {
            auto & motor = lowcmd->msg_.motor_cmd()[i];
            motor.kp() = 0;
            motor.kd() = kd[i];
            motor.dq() = 0;
            motor.tau() = 0;
        }

        // 状态转移改为遥控器 DSL 配置驱动（config.yaml: FSM.Exit.transitions）：
        //   F1+Y -> Box, F1+B -> Box1, F1+A -> Bow（在 FSMState 构造函数中注册）

        auto rpy = lowstate->msg_.imu_state().rpy();

        if(std::abs(rpy[0])>1.0f || std::abs(rpy[1])>0.8f)  // if the robot is in a bad state, switch to passive mode to avoid damage
        {
            loco_client_.SwitchToInternalCtrl(unitree::robot::g1::InternalFsmMode::PASSIVE);
        }
        else{
            loco_client_.SwitchToInternalCtrl(unitree::robot::g1::InternalFsmMode::WALKRUN);
        }
        lowcmd->unlockAndPublish();
    }

    void run()
    {
        lowstate->update();
        if(keyboard) keyboard->update();
        for(int i(0); i < lowcmd->msg_.motor_cmd().size(); ++i)
        {
            lowcmd->msg_.motor_cmd()[i].q() = lowstate->msg_.motor_state()[i].q();
        }
    }

private:
    unitree::robot::g1::LocoClient loco_client_;

};

REGISTER_FSM(State_Exit)
