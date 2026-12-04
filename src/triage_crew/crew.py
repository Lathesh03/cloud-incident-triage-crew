"""Incident triage crew: four agents, sequential, configured from YAML."""

from __future__ import annotations

from typing import List

from crewai import Agent, Crew, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.llms.base_llm import BaseLLM
from crewai.project import CrewBase, agent, crew, task

from triage_crew.tools.log_parser_tool import LogParserTool


@CrewBase
class IncidentTriageCrew:
    """Walk one incident from logs to a status update. Nothing here changes AWS."""

    agents: List[BaseAgent]
    tasks: List[Task]

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    def __init__(self, llm: BaseLLM, verbose: bool = False) -> None:
        self.llm = llm
        self.verbose = verbose

    @agent
    def log_analyst(self) -> Agent:
        return Agent(
            config=self.agents_config["log_analyst"],  # type: ignore[index]
            llm=self.llm,
            tools=[LogParserTool()],
            verbose=self.verbose,
            allow_delegation=False,
            max_iter=6,
        )

    @agent
    def root_cause_investigator(self) -> Agent:
        return Agent(
            config=self.agents_config["root_cause_investigator"],  # type: ignore[index]
            llm=self.llm,
            verbose=self.verbose,
            allow_delegation=False,
            max_iter=4,
        )

    @agent
    def remediation_planner(self) -> Agent:
        return Agent(
            config=self.agents_config["remediation_planner"],  # type: ignore[index]
            llm=self.llm,
            verbose=self.verbose,
            allow_delegation=False,
            max_iter=4,
        )

    @agent
    def customer_communicator(self) -> Agent:
        return Agent(
            config=self.agents_config["customer_communicator"],  # type: ignore[index]
            llm=self.llm,
            verbose=self.verbose,
            allow_delegation=False,
            max_iter=4,
        )

    @task
    def log_analysis(self) -> Task:
        return Task(config=self.tasks_config["log_analysis"])  # type: ignore[index]

    @task
    def root_cause(self) -> Task:
        return Task(config=self.tasks_config["root_cause"])  # type: ignore[index]

    @task
    def remediation(self) -> Task:
        return Task(config=self.tasks_config["remediation"])  # type: ignore[index]

    @task
    def stakeholder_update(self) -> Task:
        return Task(config=self.tasks_config["stakeholder_update"])  # type: ignore[index]

    @crew
    def crew(self) -> Crew:
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=self.verbose,
            memory=False,
        )
