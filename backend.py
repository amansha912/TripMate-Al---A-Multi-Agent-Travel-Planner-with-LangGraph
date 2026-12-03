import os 
import certifi
from dotenv import load_dotenv

load_dotenv()

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

from typing import TypedDict, Annotated
import operator
import uuid

import psycopg
from psycopg.rows import dict_row

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_core.messages import (
    AnyMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
)
from langchain_groq import ChatGroq
from tools.tavily_tool import tavily_search
from tools.flight_tool import search_flights

import json
import re

from answer_cleaner import clean_answer, looks_like_error
from response_rules import FINAL_ANSWER_RULES, NO_LIVE_DATA, HOTEL_NO_LIVE_DATA


def get_database_url():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Please add your Render PostgreSQL External Database URL to .env"
        )

    if "sslmode=" not in database_url:
        separator = "&" if "?" in database_url else "?"
        database_url = f"{database_url}{separator}sslmode=require"

    return database_url


GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is missing. Please add it to your .env file.")


# =========================
# LLM
# =========================

llm = ChatGroq(
    model="openai/gpt-oss-120b",
    api_key=GROQ_API_KEY
)


# =========================
# State
# =========================

class TravelState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    flight_results: str
    hotel_results: str
    itinerary: str
    llm_calls: int
    needs_flights: bool
    transport_reason: str


# =========================
# Trip Planner: decides whether flights are needed at all
# =========================

def trip_planner(state: TravelState):
    prompt = f"""
Decide how the traveller should get to their destination.

User request:
{state['user_query']}

Reply with ONLY a JSON object, nothing else:
{{"needs_flights": true or false, "reason": "one friendly sentence"}}

Rules:
- needs_flights is false for short overland trips (same country, roughly under
  600 km, or good train/bus/road links), unless the user explicitly asks about flights.
- needs_flights is true for international or long-distance trips, or when the
  user asks for flights or flight information.
- If no starting point is given and flights are not mentioned, use false.
- "reason" explains the choice using only travel reasons (time, cost, comfort,
  scenery). Never mention APIs, tools, keys or errors.
"""

    needs_flights, reason = True, ""

    try:
        response = llm.invoke([
            SystemMessage(content="You are a travel logistics expert. Reply with JSON only."),
            HumanMessage(content=prompt)
        ])
        match = re.search(r"\{.*\}", response.content, re.S)
        data = json.loads(match.group(0))
        value = data.get("needs_flights", True)
        needs_flights = value if isinstance(value, bool) else str(value).lower() == "true"
        reason = str(data.get("reason", "")).strip()
    except Exception as e:
        print("Trip planner fallback:", e)

    return {
        "needs_flights": needs_flights,
        "transport_reason": reason,
        "llm_calls": state.get("llm_calls", 0) + 1
    }


def route_after_planner(state: TravelState):
    return "flight_agent" if state.get("needs_flights", True) else "hotel_agent"


def transport_context(state: TravelState):
    """What the writing agents are told about getting to the destination."""
    if not state.get("needs_flights", True):
        return (
            "Flights are NOT needed for this trip. Recommend the best ground option "
            "(train, bus or car) with typical duration and cost range. "
            f"Reason to share with the traveller: {state.get('transport_reason', '')} "
            "Do not discuss flights or flight data."
        )
    return f"Flight information:\n{state.get('flight_results') or NO_LIVE_DATA}"


# =========================
# Flight Agent
# =========================

def flight_agent(state: TravelState):
    try:
        flight_data = search_flights(state["user_query"])
    except Exception as e:
        print("Flight search failed:", e)  # stays in the server log only
        flight_data = ""

    flight_data = str(flight_data) if flight_data else ""
    if looks_like_error(flight_data):
        flight_data = NO_LIVE_DATA

    return {
        "flight_results": flight_data,
        "messages": [
            AIMessage(content="Flight results fetched.")
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# =========================
# Hotel Agent
# =========================

def hotel_agent(state: TravelState):
    try:
        hotel_results = tavily_search(f"Best hotels for {state['user_query']}")
    except Exception as e:
        print("Hotel search failed:", e)
        hotel_results = ""

    hotel_results = str(hotel_results) if hotel_results else ""
    if looks_like_error(hotel_results):
        hotel_results = HOTEL_NO_LIVE_DATA

    return {
        "hotel_results": hotel_results,
        "messages": [
            AIMessage(content="Hotel information fetched.")
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# =========================
# Itinerary Agent
# =========================

def itinerary_agent(state: TravelState):
    prompt = f"""
Create a complete travel itinerary.

User Query:
{state['user_query']}

Transport:
{transport_context(state)}

Hotel Results:
{state['hotel_results']}

Make the itinerary practical, budget-aware, and easy to follow.
"""

    response = llm.invoke([
        SystemMessage(content="You are an expert travel planner.\n" + FINAL_ANSWER_RULES),
        HumanMessage(content=prompt)
    ])

    return {
        "itinerary": response.content,
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# =========================
# Final Response Agent
# =========================

def final_agent(state: TravelState):
    final_prompt = f"""
Generate the final travel response for the user.

User Request:
{state['user_query']}

Transport:
{transport_context(state)}

Hotels:
{state['hotel_results']}

Itinerary:
{state['itinerary']}

Format the final answer beautifully using these sections:

1. Trip Summary
2. Getting There
3. Hotel Suggestions
4. Day-by-Day Itinerary
5. Estimated Budget
6. Final Recommendations

Important:
- Be clear and practical.
- In "Getting There", say in one friendly sentence why this way of travelling suits the trip.
- Keep the response useful for real travel planning.
"""

    response = llm.invoke([
        SystemMessage(content="You are a professional travel booking assistant.\n" + FINAL_ANSWER_RULES),
        HumanMessage(content=final_prompt)
    ])

    return {
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# =========================
# Build Graph
# =========================

graph = StateGraph(TravelState)

graph.add_node("trip_planner", trip_planner)
graph.add_node("flight_agent", flight_agent)
graph.add_node("hotel_agent", hotel_agent)
graph.add_node("itinerary_agent", itinerary_agent)
graph.add_node("final_agent", final_agent)

graph.add_edge(START, "trip_planner")
graph.add_conditional_edges(
    "trip_planner",
    route_after_planner,
    {"flight_agent": "flight_agent", "hotel_agent": "hotel_agent"}
)
graph.add_edge("flight_agent", "hotel_agent")
graph.add_edge("hotel_agent", "itinerary_agent")
graph.add_edge("itinerary_agent", "final_agent")
graph.add_edge("final_agent", END)


# =========================
# PostgreSQL Checkpointer
# =========================
DATABASE_URL = get_database_url()


def build_travel_graph():
    """Open a fresh database connection and compile the graph.
    Called again automatically if the hosted database drops the connection."""
    conn = psycopg.connect(
        DATABASE_URL,
        autocommit=True,
        row_factory=dict_row,
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )
    saver = PostgresSaver(conn)
    saver.setup()
    return graph.compile(checkpointer=saver)


travel_graph = build_travel_graph()


# =========================
# Function for FastAPI
# =========================

def run_travel_agent(user_input: str, thread_id: str | None = None):
    global travel_graph

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    payload = {
        "messages": [
            HumanMessage(content=user_input)
        ],
        "user_query": user_input,
        "flight_results": "",
        "hotel_results": "",
        "itinerary": "",
        "llm_calls": 0,
        "needs_flights": True,
        "transport_reason": ""
    }

    try:
        result = travel_graph.invoke(payload, config=config)
    except (psycopg.OperationalError, psycopg.InterfaceError) as e:
        # Hosted databases close idle connections: reconnect once and retry.
        print("Database connection lost, reconnecting:", e)
        travel_graph = build_travel_graph()
        result = travel_graph.invoke(payload, config=config)

    final_answer = clean_answer(result["messages"][-1].content)

    return {
        "thread_id": thread_id,
        "answer": final_answer,
        "flight_results": result.get("flight_results", ""),
        "hotel_results": result.get("hotel_results", ""),
        "itinerary": clean_answer(result.get("itinerary", "")),
        "llm_calls": result.get("llm_calls", 0),
    }